"""
Module debate cho các agent - AutoGen 0.4+ Implementation.

MULTI-ROUND DEBATE MECHANISM (theo bài báo AlphaAgents):
- Round 1: Mỗi agent đưa ra ý kiến ban đầu dựa trên tools
- Round 2+: Agents xem xét arguments của agents khác, có thể UPDATE opinion
- Convergence: Dừng khi đồng thuận (3/3 hoặc 2/3 stable) hoặc max rounds

Sử dụng RoundRobinGroupChat cho multi-agent orchestration.
Đảm bảo tất cả 3 agents + orchestrator đều được gọi đúng thứ tự trong mỗi round.
LLM tự chủ động gọi FunctionTools để lấy dữ liệu.

Author: AlphaAgents R&D Team
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from autogen_agentchat.conditions import MaxMessageTermination, TextMentionTermination
from autogen_agentchat.teams import RoundRobinGroupChat
from autogen_core.models import ChatCompletionClient

from src.schemas import AgentResponse, ConsensusResult, Recommendation, DebateRound
from src.utils.debate_logger import DebateLogger

from .roles import (
    create_debate_orchestrator,
    create_fundamental_agent,
    create_sentiment_agent,
    create_valuation_agent,
)

logger = logging.getLogger(__name__)


@dataclass
class AgentOpinion:
    """Lưu trữ opinion của một agent qua các rounds."""
    agent_name: str
    action: str  # BUY, HOLD, SELL
    confidence: float
    target_weight: float
    reasoning: str
    risk_level: str
    round_number: int


@dataclass
class DebateRoundSummary:
    """Tóm tắt một round debate."""
    round_number: int
    opinions: Dict[str, AgentOpinion] = field(default_factory=dict)
    consensus_reached: bool = False
    consensus_action: Optional[str] = None


def check_convergence(
    current_opinions: Dict[str, AgentOpinion],
    previous_opinions: Optional[Dict[str, AgentOpinion]] = None
) -> Tuple[bool, str]:
    """
    Kiểm tra convergence theo bài báo AlphaAgents.

    Returns:
        Tuple[converged: bool, reason: str]
    """
    if len(current_opinions) < 3:
        return False, "Chưa đủ 3 agents"

    actions = [op.action for op in current_opinions.values()]

    # Case 1: 3/3 đồng thuận
    if len(set(actions)) == 1:
        return True, f"UNANIMOUS: 3/3 agents đồng thuận {actions[0]}"

    # Case 2: 2/3 đồng thuận và stable (không đổi từ round trước)
    action_counts = Counter(actions)
    majority_action, majority_count = action_counts.most_common(1)[0]

    if majority_count >= 2:
        if previous_opinions:
            prev_actions = [op.action for op in previous_opinions.values()]
            prev_counts = Counter(prev_actions)
            prev_majority = prev_counts.most_common(1)[0][0] if prev_counts else None

            # Nếu majority action giống round trước → stable
            if prev_majority == majority_action:
                return True, f"STABLE_MAJORITY: 2/3 agents giữ nguyên {majority_action}"

    return False, f"Chưa convergence: {dict(action_counts)}"


class AgentDebate:
    """
    Lớp quản lý Multi-Round Debate giữa các agent.

    MULTI-ROUND DEBATE MECHANISM (theo bài báo AlphaAgents):
    - Round 1: Mỗi agent đưa ra ý kiến ban đầu dựa trên tools
    - Round 2+: Agents xem xét arguments của agents khác, có thể UPDATE opinion
    - Convergence: Dừng khi đồng thuận hoặc max rounds

    Sử dụng RoundRobinGroupChat để đảm bảo TẤT CẢ 3 agents + orchestrator
    đều được gọi đúng thứ tự trong mỗi round:
    sentiment_agent → valuation_agent → fundamental_agent → debate_orchestrator

    LLM tự chủ động gọi FunctionTools để lấy dữ liệu.
    """

    def __init__(
        self,
        model_client: Optional[ChatCompletionClient] = None,
        max_debate_rounds: int = 3,
        require_convergence: bool = True
    ):
        """
        Khởi tạo AgentDebate với Multi-Round Debate capability.

        Args:
            model_client: ChatCompletionClient đã được khởi tạo.
                         Nếu None, sẽ tự động tạo từ model_client.py
            max_debate_rounds: Số rounds tối đa (default: 3)
            require_convergence: Yêu cầu convergence trước khi kết thúc
        """
        if model_client is None:
            from src.llm.model_client import get_model_client
            model_client = get_model_client()

        self.model_client = model_client
        self.max_debate_rounds = max_debate_rounds
        self.require_convergence = require_convergence

        # Lưu trữ debate history
        self.debate_history: List[DebateRoundSummary] = []
        self.current_round = 0

        # Debate logger (sẽ được khởi tạo khi run_analysis)
        self.debate_logger: Optional[DebateLogger] = None

        self._init_agents()
        logger.info(f"AgentDebate initialized with Multi-Round Debate (max_rounds={max_debate_rounds})")

    def _init_agents(self) -> None:
        """Tạo các AutoGen AssistantAgent."""
        self.sentiment_agent = create_sentiment_agent(self.model_client)
        self.valuation_agent = create_valuation_agent(self.model_client)
        self.fundamental_agent = create_fundamental_agent(self.model_client)
        self.orchestrator = create_debate_orchestrator(self.model_client)

    def _extract_json(self, text: str) -> Optional[Dict[str, Any]]:
        """Trích xuất JSON từ text response."""
        if not text:
            return None

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        json_match = re.search(r"\{.*\}", text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except json.JSONDecodeError:
                pass

        return None

    def _get_fallback_response(self) -> Dict[str, Any]:
        """Response mặc định khi có lỗi."""
        return {
            "action": "HOLD",
            "confidence": 0.3,
            "target_weight": 0.0,
            "reasoning": "Không đủ dữ liệu để phân tích",
            "risk_level": "MEDIUM",
        }

    def _create_round_team(
        self,
        ticker: str,
        round_number: int,
        previous_opinions: Optional[Dict[str, AgentOpinion]] = None
    ) -> RoundRobinGroupChat:
        """
        Tạo RoundRobinGroupChat team cho MỘT round debate.

        RoundRobinGroupChat đảm bảo TẤT CẢ agents được gọi theo thứ tự cố định:
        sentiment_agent → valuation_agent → fundamental_agent → debate_orchestrator
        
        MỖI AGENT CHỈ PHẢN HỒI 1 LẦN để tránh Echo Chamber.

        Giải quyết vấn đề SelectorGroupChat bỏ sót agents trong một round.

        Args:
            ticker: Mã cổ phiếu cần phân tích
            round_number: Số thứ tự round (1, 2, 3...)
            previous_opinions: Opinions từ round trước (để agents xem xét)

        Returns:
            RoundRobinGroupChat team cho round này
        """
        # Round cuối: Cần FINAL_CONSENSUS để kết thúc sớm nếu có
        is_final_round = round_number >= self.max_debate_rounds

        # Termination: Theo AlphaAgents paper - "at least 2 turns per agent"
        # max_turns = 8: 4 agents x 2 turns = 8 messages
        # Turn 1-4: Agents speak lần 1 (initial refinement)
        # Turn 5-8: Agents speak lần 2 (rebuttal/consensus nếu cần)
        termination = MaxMessageTermination(8)
        if is_final_round:
            termination = termination | TextMentionTermination("FINAL_CONSENSUS")

        # RoundRobinGroupChat: agents được gọi theo thứ tự trong list
        # Thứ tự: sentiment → valuation → fundamental → orchestrator
        return RoundRobinGroupChat(
            participants=[
                self.sentiment_agent,
                self.valuation_agent,
                self.fundamental_agent,
                self.orchestrator,
            ],
            termination_condition=termination,
        )

    async def _run_single_agent_round1(self, agent, ticker: str) -> Dict[str, Any]:
        """
        Chạy một agent độc lập cho Round 1 để đảm bảo phân tích độc lập.
        
        Mỗi agent được chạy trong môi trường cô lập (isolated environment) để tránh
        hiện tượng "Echo Chamber" - việc agents bị ảnh hưởng bởi kết luận của nhau.
        
        Args:
            agent: AutoGen AssistantAgent cần chạy
            ticker: Mã cổ phiếu cần phân tích
            
        Returns:
            Dict chứa recommendation JSON từ agent
        """
        # Determine specific tool instruction based on agent name
        tool_instruction = "Call tools to fetch real data"
        if agent.name == "sentiment_agent":
            tool_instruction = f"Use tool `get_sentiment_data('{ticker}')` to fetch news"
        elif agent.name == "valuation_agent":
            tool_instruction = f"Use tool `get_price_stats('{ticker}')` to fetch price data"
        elif agent.name == "fundamental_agent":
            tool_instruction = f"Use tool `analyze_fundamental('{ticker}')` to fetch financial data"

        from src.settings import SECTOR_MAP

        # Determine sector
        sector = SECTOR_MAP.get(ticker, "Unknown")

        task = f"""🎯 ROUND 1 - INDEPENDENT ANALYSIS for {ticker} (Sector: {sector})

Your task:
1. {tool_instruction} (MANDATORY STEP)
2. Analyze INDEPENDENTLY (ignore other agents' opinions)
3. Return recommendation JSON: {{"action": "BUY|HOLD|SELL", "confidence": 0.0-1.0, "target_weight": 0.0-1.0, "reasoning": "...", "risk_level": "LOW|MEDIUM|HIGH"}}
"""
        try:
            # Create isolated team with single agent
            team = RoundRobinGroupChat(
                participants=[agent],
                termination_condition=MaxMessageTermination(10)
            )
            
            if self.debate_logger:
                self.debate_logger.logger.info(f"DEBUG: Starting run for agent {agent.name}")
            
            result = await team.run(task=task)
            
            if self.debate_logger:
                self.debate_logger.logger.info(f"DEBUG: Run finished for {agent.name}. Messages: {len(result.messages)}")

            # Extract JSON from agent's last message
            for msg in reversed(result.messages):
                source = getattr(msg, 'source', 'UNKNOWN')
                content = getattr(msg, 'content', '')
                
                if self.debate_logger:
                    self.debate_logger.logger.info(f"DEBUG: Msg from {source}: {content[:100]}...")
                
                if source == agent.name:
                    if self.debate_logger:
                        self.debate_logger.logger.info(f"DEBUG: Agent {agent.name} raw response: {content}")
                    parsed = self._extract_json(content)
                    if parsed:
                        return parsed
                        
        except Exception as e:
            logger.error(f"❌ Error in independent analysis for {agent.name}: {e}")
            if self.debate_logger:
                self.debate_logger.log_error(f"Error in independent analysis for {agent.name}: {e}", e)
            
        # Fallback if parsing failed
        logger.warning(f"⚠️ Using fallback response for {agent.name}")
        return self._get_fallback_response()

    async def _execute_round1_parallel(self, ticker: str) -> Dict[str, AgentOpinion]:
        """
        Thực thi Round 1 với 3 agents chạy song song để đảm bảo phân tích độc lập.
        
        Args:
            ticker: Mã cổ phiếu cần phân tích
            
        Returns:
            Dict[agent_name, AgentOpinion] chứa opinions từ 3 agents
        """
        # Define parallel tasks for 3 agents
        tasks = [
            self._run_single_agent_round1(self.sentiment_agent, ticker),
            self._run_single_agent_round1(self.valuation_agent, ticker),
            self._run_single_agent_round1(self.fundamental_agent, ticker)
        ]
        
        # Execute concurrently
        results = await asyncio.gather(*tasks)
        
        # Convert results to AgentOpinion objects
        opinions = {}
        agents = [self.sentiment_agent, self.valuation_agent, self.fundamental_agent]
        
        for agent, result in zip(agents, results):
            opinions[agent.name] = AgentOpinion(
                agent_name=agent.name,
                action=result.get('action', 'HOLD'),
                confidence=result.get('confidence', 0.5),
                target_weight=result.get('target_weight', 0.0),
                reasoning=result.get('reasoning', ''),
                risk_level=result.get('risk_level', 'MEDIUM'),
                round_number=1
            )
        
        return opinions

    def _extract_opinions_from_messages(
        self,
        messages: List,
        round_number: int
    ) -> Dict[str, AgentOpinion]:
        """Trích xuất opinions của các agents từ messages."""
        opinions = {}

        for msg in messages:
            agent_name = getattr(msg, 'source', 'unknown')
            content = getattr(msg, 'content', '')

            if agent_name in ['sentiment_agent', 'valuation_agent', 'fundamental_agent']:
                if isinstance(content, str):
                    parsed = self._extract_json(content)
                    if parsed and 'action' in parsed:
                        opinions[agent_name] = AgentOpinion(
                            agent_name=agent_name,
                            action=parsed.get('action', 'HOLD'),
                            confidence=parsed.get('confidence', 0.5),
                            target_weight=parsed.get('target_weight', 0.0),
                            reasoning=parsed.get('reasoning', ''),
                            risk_level=parsed.get('risk_level', 'MEDIUM'),
                            round_number=round_number
                        )

        return opinions

    async def run_analysis_async(self, ticker: str, max_turns_per_round: int = 12) -> ConsensusResult:
        """
        Chạy MULTI-ROUND DEBATE theo bài báo AlphaAgents.

        MULTI-ROUND DEBATE MECHANISM (với RoundRobinGroupChat):
        - Round 1: Mỗi agent đưa ra ý kiến ban đầu dựa trên tools
        - Round 2+: Agents xem xét arguments của agents khác, có thể UPDATE opinion
        - Convergence: Dừng khi đồng thuận (3/3 hoặc 2/3 stable) hoặc max rounds

        RoundRobinGroupChat đảm bảo TẤT CẢ 4 participants (3 agents + orchestrator)
        đều được gọi đúng thứ tự trong mỗi round.

        Args:
            ticker: Mã cổ phiếu cần phân tích
            max_turns_per_round: Số lượt tối đa mỗi round (default=12 cho 3 cycles)

        Returns:
            ConsensusResult với recommendation cuối cùng và debate history
        """
        logger.info(f"🚀 Starting Multi-Round Debate for {ticker} (max {self.max_debate_rounds} rounds)")

        # Khởi tạo debate logger
        self.debate_logger = DebateLogger(ticker)
        self.debate_logger.logger.info(f"Max rounds: {self.max_debate_rounds}")

        # Reset state cho analysis mới
        self.debate_history = []
        self.current_round = 0
        all_messages = []

        previous_opinions: Optional[Dict[str, AgentOpinion]] = None
        final_result = None
        convergence_reason = ""

        for round_num in range(1, self.max_debate_rounds + 1):
            self.current_round = round_num
            logger.info(f"📍 ROUND {round_num}/{self.max_debate_rounds} for {ticker}")
            self.debate_logger.log_round_start(round_num, self.max_debate_rounds)

            current_opinions = {}
            round_messages = []

            if round_num == 1:
                # ---------------------------------------------------------
                # ROUND 1: PARALLEL EXECUTION (INDEPENDENT ANALYSIS)
                # ---------------------------------------------------------
                # Chạy 3 agents song song để đảm bảo độc lập, tránh "Echo Chamber"
                logger.info("⚡ Running Round 1 in PARALLEL mode for independence")
                
                # Execute all agents concurrently
                current_opinions = await self._execute_round1_parallel(ticker)
                
                # Log all opinions
                for agent_name, opinion in current_opinions.items():
                    self.debate_logger.log_agent_opinion(
                        agent_name,
                        opinion.action,
                        opinion.confidence,
                        opinion.reasoning
                    )
            else:
                # ---------------------------------------------------------
                # ROUND 2+: SEQUENTIAL DEBATE (EXISTING LOGIC)
                # ---------------------------------------------------------
                # Tạo team cho round này
                team = self._create_round_team(
                    ticker=ticker,
                    round_number=round_num,
                    previous_opinions=previous_opinions
                )

                # Tạo task với context từ round trước
                task = self._build_round_task(ticker, round_num, previous_opinions)

                # Chạy round
                result = await team.run(task=task)
                all_messages.extend(result.messages)

                # Log messages từ round này
                for msg in result.messages:
                    agent_name = getattr(msg, 'source', 'unknown')
                    content = getattr(msg, 'content', '')
                    if content:
                        # Log full content without truncation
                        content_str = str(content)
                        self.debate_logger.log_agent_message(agent_name, content_str, "response")

                # Trích xuất opinions từ round này
                current_opinions = self._extract_opinions_from_messages(result.messages, round_num)

                # Log opinions
                for agent_name, opinion in current_opinions.items():
                    self.debate_logger.log_agent_opinion(
                        agent_name,
                        opinion.action,
                        opinion.confidence,
                        opinion.reasoning
                    )

            # Lưu round summary
            round_summary = DebateRoundSummary(
                round_number=round_num,
                opinions=current_opinions
            )
            self.debate_history.append(round_summary)

            logger.info(f"📊 Round {round_num} opinions: {[f'{k}: {v.action}' for k, v in current_opinions.items()]}")

            # Kiểm tra convergence
            converged, reason = check_convergence(current_opinions, previous_opinions)

            # Log convergence check
            opinions_dict = {k: {"action": v.action, "confidence": v.confidence} for k, v in current_opinions.items()}
            self.debate_logger.log_convergence_check(opinions_dict, converged, reason)
            
            # Force flush after each round
            for handler in self.debate_logger.logger.handlers:
                handler.flush()

            if converged:
                convergence_reason = reason
                logger.info(f"✅ CONVERGENCE reached at round {round_num}: {reason}")
                round_summary.consensus_reached = True

                # Tìm majority action
                actions = [op.action for op in current_opinions.values()]
                round_summary.consensus_action = Counter(actions).most_common(1)[0][0]
                break

            # Kiểm tra nếu có FINAL_CONSENSUS trong messages (chỉ cho Round 2+, vì Round 1 không có result.messages)
            if round_num > 1 and 'result' in locals():
                for msg in result.messages:
                    content = getattr(msg, 'content', '')
                    if isinstance(content, str) and 'FINAL_CONSENSUS' in content:
                        final_result = result
                        break

            if final_result:
                break

            # Chuẩn bị cho round tiếp theo
            previous_opinions = current_opinions

        # Parse kết quả cuối cùng
        return self._parse_multiround_result(
            ticker=ticker,
            all_messages=all_messages,
            debate_history=self.debate_history,
            convergence_reason=convergence_reason
        )

    def _build_round_task(
        self,
        ticker: str,
        round_num: int,
        previous_opinions: Optional[Dict[str, AgentOpinion]]
    ) -> str:
        """Xây dựng task prompt cho một round."""
        
        # Determine sector
        from src.settings import SECTOR_MAP
        sector = SECTOR_MAP.get(ticker, "Unknown")

        is_first_round = round_num == 1
        is_final_round = round_num >= self.max_debate_rounds

        if is_first_round:
            return f"""🎯 ROUND 1 - INITIAL ANALYSIS cho mã {ticker} (Sector: {sector})

Mỗi agent hãy:
1. Gọi tools để lấy dữ liệu thực tế
2. Phân tích độc lập
3. Đưa ra recommendation JSON: {{"action": "BUY|HOLD|SELL", "confidence": 0.0-1.0, "target_weight": 0.0-1.0, "reasoning": "...", "risk_level": "LOW|MEDIUM|HIGH"}}

THỨ TỰ: sentiment_agent → valuation_agent → fundamental_agent → debate_orchestrator (tổng hợp tạm)
"""
        else:
            # Build context từ previous round
            prev_context = "\n📋 KẾT QUẢ ROUND TRƯỚC:\n"
            if previous_opinions:
                for agent_name, opinion in previous_opinions.items():
                    prev_context += f"""
🔹 {agent_name}: {opinion.action} (confidence: {opinion.confidence:.0%})
   Lý do: {opinion.reasoning}
"""

            if is_final_round:
                return f"""🎯 ROUND CUỐI ({round_num}) - FINAL CONSENSUS cho mã {ticker}
{prev_context}

⚠️ ĐÂY LÀ ROUND CUỐI - PHẢI ĐƯA RA QUYẾT ĐỊNH CUỐI CÙNG

Mỗi agent hãy:
1. XEM XÉT arguments của các agents khác từ round trước
2. CÓ THỂ thay đổi opinion nếu thấy arguments thuyết phục
3. Đưa ra recommendation JSON (có thể giữ nguyên hoặc update)

QUY TẮC QUAN TRỌNG:
- Nếu đồng thuận với Consensus thì PHẢI giải thích tại sao chấp nhận thỏa hiệp (ví dụ: "Tôi vẫn thấy tốt, nhưng đồng ý HOLD vì lo ngại rủi ro thị trường mà Valuation đã chỉ ra").
- KHÔNG ĐƯỢC copy nguyên văn lời của Orchestrator.
- TOÀN BỘ câu trả lời phải là TIẾNG VIỆT.

debate_orchestrator: PHẢI đưa ra "FINAL_CONSENSUS:" với JSON kết quả cuối cùng.
"""
            else:
                return f"""🎯 ROUND {round_num} - DEBATE & CRITIQUE cho mã {ticker}
{prev_context}

⚠️ QUAN TRỌNG:
- Đây là vòng TRANH LUẬN. Đừng vội đồng ý với "Kết quả round trước" nếu bạn thấy chưa thuyết phục.
- Hãy BẢO VỆ quan điểm chuyên môn của bạn (Sentiment/Valuation/Fundamental) trừ khi có bằng chứng phản bác cực mạnh.
- Nếu bạn là Valuation Agent và thấy rủi ro cao, hãy tiếp tục cảnh báo.
- Nếu bạn là Fundamental Agent và thấy tiềm năng tốt, hãy tiếp tục bảo vệ.
- TOÀN BỘ câu trả lời phải là TIẾNG VIỆT.

Mỗi agent hãy:
1. ĐỌC KỸ arguments của các agents khác.
2. PHẢN BIỆN (Critique): Chỉ ra điểm yếu hoặc thiếu sót trong lập luận của đối phương.
3. CẬP NHẬT hoặc BẢO LƯU:
   - Chỉ thay đổi opinion nếu bị thuyết phục hoàn toàn.
   - Nếu giữ nguyên, hãy đưa ra lý do mạnh mẽ hơn.
4. Đưa ra recommendation JSON.

THỨ TỰ: sentiment_agent → valuation_agent → fundamental_agent → debate_orchestrator (đánh giá convergence)
"""

    def _parse_multiround_result(
        self,
        ticker: str,
        all_messages: List,
        debate_history: List[DebateRoundSummary],
        convergence_reason: str
    ) -> ConsensusResult:
        """Parse kết quả từ Multi-Round Debate."""
        final_response = self._get_fallback_response()
        agent_contributions = []

        # Tìm FINAL_CONSENSUS từ messages
        for msg in reversed(all_messages):
            content = getattr(msg, 'content', '')
            if isinstance(content, str) and 'FINAL_CONSENSUS' in content:
                parsed = self._extract_json(content)
                if parsed:
                    final_response = parsed
                    break

        # Nếu không có FINAL_CONSENSUS nhưng có convergence, tạo từ opinions
        if final_response.get('reasoning') == 'Không đủ dữ liệu để phân tích' and debate_history:
            last_round = debate_history[-1]
            if last_round.opinions:
                # Lấy majority opinion
                actions = [op.action for op in last_round.opinions.values()]
                majority_action = Counter(actions).most_common(1)[0][0]

                # Tính average confidence từ agents có cùng action
                same_action_opinions = [op for op in last_round.opinions.values() if op.action == majority_action]
                avg_confidence = sum(op.confidence for op in same_action_opinions) / len(same_action_opinions)
                avg_weight = sum(op.target_weight for op in same_action_opinions) / len(same_action_opinions)

                # Tổng hợp reasoning
                reasonings = [op.reasoning for op in same_action_opinions]
                combined_reasoning = " | ".join(reasonings[:2])  # Lấy 2 reasoning đầu

                final_response = {
                    "action": majority_action,
                    "confidence": avg_confidence,
                    "target_weight": avg_weight,
                    "reasoning": f"[Multi-Round Consensus] {combined_reasoning}",
                    "risk_level": same_action_opinions[0].risk_level if same_action_opinions else "MEDIUM"
                }

        # Thu thập contributions từ round cuối (final opinions)
        if debate_history:
            last_round = debate_history[-1]
            for agent_name, opinion in last_round.opinions.items():
                try:
                    agent_contributions.append(AgentResponse(
                        agent_name=agent_name,
                        ticker=ticker,
                        recommendation=Recommendation(
                            action=opinion.action,
                            confidence=opinion.confidence,
                            target_weight=opinion.target_weight,
                            reasoning=opinion.reasoning,
                            risk_level=opinion.risk_level
                        ),
                        supporting_data={
                            "mode": "multi_round_debate",
                            "round": opinion.round_number,
                            "total_rounds": len(debate_history)
                        },
                        timestamp=datetime.now().isoformat(),
                    ))
                except Exception:
                    pass

        # Build debate summary
        debate_summary = self._build_debate_summary(debate_history, convergence_reason, all_messages)

        logger.info(f"✅ Multi-Round Debate complete: {final_response.get('action', 'HOLD')} "
                   f"(confidence: {final_response.get('confidence', 0.5):.2f}, rounds: {len(debate_history)})")

        # Log kết quả cuối cùng
        if self.debate_logger:
            self.debate_logger.log_final_result(
                action=final_response.get('action', 'HOLD'),
                confidence=final_response.get('confidence', 0.5),
                reasoning=final_response.get('reasoning', ''),
                total_rounds=len(debate_history)
            )
            logger.info(f"📝 Log saved to: {self.debate_logger.get_log_path()}")

        # Convert internal history to schema history
        schema_history = []
        for round_summary in debate_history:
            opinions_dict = {}
            for agent, op in round_summary.opinions.items():
                opinions_dict[agent] = {
                    "action": op.action,
                    "confidence": op.confidence,
                    "reasoning": op.reasoning,
                    "risk_level": op.risk_level,
                    "target_weight": op.target_weight
                }
            
            schema_history.append(DebateRound(
                round_number=round_summary.round_number,
                opinions=opinions_dict,
                consensus_reached=round_summary.consensus_reached,
                consensus_action=round_summary.consensus_action
            ))

        return ConsensusResult(
            ticker=ticker,
            final_recommendation=Recommendation(**final_response),
            agent_contributions=agent_contributions,
            debate_summary=debate_summary,
            debate_history=schema_history,
            confidence_score=final_response.get("confidence", 0.5),
            timestamp=datetime.now().isoformat(),
        )

    def _build_debate_summary(
        self,
        debate_history: List[DebateRoundSummary],
        convergence_reason: str,
        all_messages: List
    ) -> str:
        """Xây dựng tóm tắt debate."""
        summary_parts = [
            f"📊 MULTI-ROUND DEBATE SUMMARY",
            f"Tổng số rounds: {len(debate_history)}",
            f"Tổng messages: {len(all_messages)}",
        ]

        if convergence_reason:
            summary_parts.append(f"Convergence: {convergence_reason}")

        # Chi tiết từng round
        for round_summary in debate_history:
            round_info = f"\n🔹 Round {round_summary.round_number}: "
            if round_summary.opinions:
                opinions_str = ", ".join([f"{k.split('_')[0][:4]}={v.action}"
                                          for k, v in round_summary.opinions.items()])
                round_info += opinions_str
            if round_summary.consensus_reached:
                round_info += f" → CONSENSUS: {round_summary.consensus_action}"
            summary_parts.append(round_info)

        return " | ".join(summary_parts)

    def run_analysis(self, ticker: str) -> ConsensusResult:
        """
        Chạy phân tích cho một mã chứng khoán (sync wrapper).

        Sử dụng RoundRobinGroupChat để debate giữa các agents.
        """
        try:
            return asyncio.run(self.run_analysis_async(ticker))
        except RuntimeError:
            # Event loop đang chạy - dùng thread
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(asyncio.run, self.run_analysis_async(ticker))
                return future.result()

    def run_multi_ticker_analysis(self, tickers: List[str]) -> List[ConsensusResult]:
        """Phân tích nhiều mã chứng khoán."""
        results = []
        for ticker in tickers:
            try:
                result = self.run_analysis(ticker)
                results.append(result)
            except Exception as e:
                logger.error(f"❌ Lỗi phân tích {ticker}: {e}")
                continue
        return results

    async def run_multi_ticker_analysis_async(
        self,
        tickers: List[str]
    ) -> List[ConsensusResult]:
        """Phân tích nhiều mã chứng khoán (async, song song)."""
        tasks = [self.run_analysis_async(ticker) for ticker in tickers]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        valid_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"❌ Lỗi phân tích {tickers[i]}: {result}")
            else:
                valid_results.append(result)
        return valid_results


def create_debate_system(
    model_client: Optional[ChatCompletionClient] = None,
    max_debate_rounds: int = 3,
    require_convergence: bool = True
) -> AgentDebate:
    """
    Tạo hệ thống Multi-Round Debate với AutoGen RoundRobinGroupChat.

    Sử dụng RoundRobinGroupChat thay vì SelectorGroupChat để đảm bảo
    TẤT CẢ 3 agents + orchestrator đều được gọi đúng thứ tự trong mỗi round.

    Args:
        model_client: ChatCompletionClient đã được khởi tạo.
                     Nếu None, sẽ tự động tạo từ model_client.py
        max_debate_rounds: Số rounds tối đa (default: 3)
        require_convergence: Yêu cầu convergence trước khi kết thúc

    Returns:
        AgentDebate instance với Multi-Round capability
    """
    return AgentDebate(
        model_client=model_client,
        max_debate_rounds=max_debate_rounds,
        require_convergence=require_convergence
    )


async def run_team_debate(
    ticker: str,
    model_client: Optional[ChatCompletionClient] = None,
    max_debate_rounds: int = 3,
    max_turns_per_round: int = 12
) -> ConsensusResult:
    """
    Chạy Multi-Round Debate (standalone function).

    Args:
        ticker: Mã cổ phiếu cần phân tích
        model_client: ChatCompletionClient (optional)
        max_debate_rounds: Số rounds tối đa
        max_turns_per_round: Số lượt tối đa mỗi round (default=12 cho 3 cycles)

    Returns:
        ConsensusResult với recommendation và debate history
    """
    debate_system = AgentDebate(
        model_client=model_client,
        max_debate_rounds=max_debate_rounds
    )
    return await debate_system.run_analysis_async(ticker, max_turns_per_round)
