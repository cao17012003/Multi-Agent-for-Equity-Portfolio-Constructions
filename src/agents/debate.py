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


def _recalculate_fundamental_score_if_needed(parsed: Dict[str, Any]) -> Dict[str, Any]:
    """
    Utility: đảm bảo fundamental_score = sum(key_score_components).

    - Đọc parsed["key_score_components"] nếu có
    - Extract số đầu tiên từ mỗi value (vd: "+30/40", "-5", "0/10 (penalty)")
    - Cộng lại và override parsed["fundamental_score"] nếu khác biệt

    Trả về dict đã được cập nhật (in-place) để tái sử dụng nhất quán
    ở nhiều nơi (Round 1 lẫn final consensus parsing).
    """
    try:
        if not isinstance(parsed, dict):
            return parsed

        components = parsed.get("key_score_components")
        if not components:
            return parsed

        # Hỗ trợ cả dict chuẩn lẫn list[tuple] hiếm gặp
        if isinstance(components, list):
            items = components
        elif isinstance(components, dict):
            items = components.items()
        else:
            return parsed

        total_score = 0
        score_details = []

        for key, value in items:
            # Giá trị có thể dạng "+30/40", "+30/40 (ROE +20, ROA +10)", "-5", "0"
            match = re.search(r"([+-]?\d+)", str(value))
            if not match:
                continue
            score = int(match.group(1))
            total_score += score
            score_details.append(f"{key}: {score}")

        if not score_details:
            return parsed

        original_score = parsed.get("fundamental_score", None)
        # Chỉ override nếu có chênh lệch rõ rệt
        if original_score is None or original_score != total_score:
            logger.warning(
                f"⚠️ Correcting Fundamental Score based on key_score_components. "
                f"LLM={original_score}, Calculated={total_score} | details={score_details}"
            )
            parsed["fundamental_score"] = total_score

        return parsed
    except Exception as e:
        logger.error(f"❌ Error recalculating fundamental_score: {e}", exc_info=True)
        return parsed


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
    Bộ điều phối Multi-Round Debate giữa các agent (Sentiment, Valuation, Fundamental).

    - Round 1: 3 agent chạy song song, phân tích độc lập dựa trên tools
    - Round 2+: RoundRobinGroupChat cho phép tranh luận tuần tự cùng orchestrator
    - Convergence: dừng khi 3/3 đồng thuận hoặc 2/3 ổn định, hoặc tới max_rounds

    Mọi con số cuối cùng (action, confidence, target_weight, risk_level)
    được tính toán DETERMINISTIC trong Python từ opinions của 3 agent,
    orchestrator chỉ cung cấp reasoning/debate_summary.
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
        """Trích xuất JSON từ text response, handling markdown fences and junk text."""
        if not text:
            return None

        # Step 1: Try direct parsing
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Step 2: Strip markdown fences (```json ... ```)
        text_cleaned = re.sub(r'```json\s*', '', text, flags=re.IGNORECASE)
        text_cleaned = re.sub(r'```\s*$', '', text_cleaned)
        
        try:
            return json.loads(text_cleaned.strip())
        except json.JSONDecodeError:
            pass

        # Step 3: Extract JSON blocks (find all { ... } patterns)
        json_matches = re.finditer(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', text_cleaned, re.DOTALL)
        json_blocks = list(json_matches)
        
        # Try parsing from last to first (most recent is usually the correct one)
        for match in reversed(json_blocks):
            try:
                parsed = json.loads(match.group())
                if isinstance(parsed, dict) and 'action' in parsed:  # Validate it's an agent response
                    logger.info(f"✅ Extracted JSON successfully (found {len(json_blocks)} blocks, used last valid one)")
                    return parsed
            except json.JSONDecodeError:
                continue

        logger.warning(f"⚠️ Failed to extract JSON from text (length: {len(text)})")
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

    async def _run_single_agent_round1(self, agent, ticker: str, question: str = None) -> Dict[str, Any]:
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
            tool_instruction = f"Use tool `get_sentiment_data('{ticker}')` to fetch news sentiment"
            
        elif agent.name == "valuation_agent":
            tool_instruction = f"Use tool `get_price_stats('{ticker}')` to fetch price data and valuation metrics"
            
        elif agent.name == "fundamental_agent":
            # Pass the user's question to the tool, which will automatically generate
            # multiple search queries internally via _generate_search_queries()
            q_param = question if question else f"Phân tích tình hình tài chính và triển vọng của {ticker}"
            tool_instruction = f"""Use tool `analyze_fundamental(ticker='{ticker}', question='{q_param}')` to fetch financial data.

📋 NOTE: The tool will automatically generate multiple search queries from your question to retrieve comprehensive information from financial reports (BCTC, BCTN, Nghị quyết)."""

        user_intent = f"\nUser Question: '{question}'" if question else ""
        
        # Build task - SPECIAL HANDLING for fundamental_agent to inject optimized prompt
        if agent.name == "fundamental_agent":
            # Concise task that relies on the strong System Message
            task = f"""🎯 ROUND 1 - INDEPENDENT ANALYSIS for {ticker}{user_intent}

⚡ CRITICAL INSTRUCTIONS:
1. Call tool `analyze_fundamental(ticker='{ticker}', question='{q_param}')` to get data
2. Calculate FUNDAMENTAL HEALTH SCORE using the methodology in your System Message
3. Return JSON exactly matching the schema in your System Message (including `fundamental_score`, `debt_equity`, `multi_year_analysis`)
4. ⚠️ DOUBLE CHECK MATH: Ensure `fundamental_score` equals Sum(Components)

ANALYZE INDEPENDENTLY. Return ONLY JSON."""
        else:
            # For other agents, use simple task
            task = f"""🎯 ROUND 1 - INDEPENDENT ANALYSIS for {ticker}{user_intent}

Your task:
1. {tool_instruction}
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
                        logger.info(f"✅ Successfully parsed JSON for {agent.name}")
                        logger.info(f"🔍 Parsed keys: {list(parsed.keys())}")

                        # SPECIAL HANDLING: đảm bảo Fundamental Score nhất quán với key_score_components
                        if agent.name == "fundamental_agent":
                            logger.info(
                                "🎯 Fundamental agent detected, enforcing fundamental_score = sum(key_score_components)"
                            )
                            parsed = _recalculate_fundamental_score_if_needed(parsed)

                        return parsed
                        
        except Exception as e:
            logger.error(f"❌ Error in independent analysis for {agent.name}: {e}")
            if self.debate_logger:
                self.debate_logger.log_error(f"Error in independent analysis for {agent.name}: {e}", e)
            
        # Fallback if parsing failed
        logger.warning(f"⚠️ Using fallback response for {agent.name}")
        return self._get_fallback_response()

    async def _execute_round1_parallel(self, ticker: str, question: str = None) -> Dict[str, AgentOpinion]:
        """
        Thực thi Round 1 với 3 agents chạy song song để đảm bảo phân tích độc lập.
        
        Args:
            ticker: Mã cổ phiếu cần phân tích
            
        Returns:
            Dict[agent_name, AgentOpinion] chứa opinions từ 3 agents
        """
        # Define parallel tasks for 3 agents
        tasks = [
            self._run_single_agent_round1(self.sentiment_agent, ticker, question),
            self._run_single_agent_round1(self.valuation_agent, ticker, question),
            self._run_single_agent_round1(self.fundamental_agent, ticker, question)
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

    async def run_analysis_async(self, ticker: str, question: str = None, max_turns_per_round: int = 12) -> ConsensusResult:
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
        all_messages: List[Any] = []

        previous_opinions: Optional[Dict[str, AgentOpinion]] = None
        convergence_reason = ""

        for round_num in range(1, self.max_debate_rounds + 1):
            self.current_round = round_num
            logger.info(f"📍 ROUND {round_num}/{self.max_debate_rounds} for {ticker}")
            self.debate_logger.log_round_start(round_num, self.max_debate_rounds)

            current_opinions = {}
            if round_num == 1:
                # ---------------------------------------------------------
                # ROUND 1: PARALLEL EXECUTION (INDEPENDENT ANALYSIS)
                # ---------------------------------------------------------
                # Chạy 3 agents song song để đảm bảo độc lập, tránh "Echo Chamber"
                logger.info("⚡ Running Round 1 in PARALLEL mode for independence")
                
                # Execute all agents concurrently
                current_opinions = await self._execute_round1_parallel(ticker, question)
                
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
                task = self._build_round_task(ticker, round_num, previous_opinions, question)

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
        previous_opinions: Optional[Dict[str, AgentOpinion]],
        question: str = None
    ) -> str:
        """Xây dựng task prompt cho một round."""
        
        # Determine sector
        from src.settings import SECTOR_MAP
        sector = SECTOR_MAP.get(ticker, "Unknown")

        is_first_round = round_num == 1
        is_final_round = round_num >= self.max_debate_rounds

        user_intent = f"\\nUser Question: '{question}'" if question else ""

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
            prev_context = "\\n📋 KẾT QUẢ ROUND TRƯỚC:\\n"
            if previous_opinions:
                for agent_name, opinion in previous_opinions.items():
                    prev_context += f"""
🔹 {agent_name}: {opinion.action} (confidence: {opinion.confidence:.0%})
   Lý do: {opinion.reasoning}
"""

            if is_final_round:
                return f"""🎯 ROUND CUỐI ({round_num}) - FINAL CONSENSUS cho mã {ticker}{user_intent}
{prev_context}

⚠️ ĐÂY LÀ ROUND CUỐI - PHẢI ĐƯA RA QUYẾT ĐỊNH CUỐI CÙNG

Mỗi agent:
1. XEM XÉT lại tất cả arguments từ các round trước
2. ĐƯA RA quyết định CUỐI CÙNG (BUY/SELL/HOLD) với target_weight

QUY TẮC QUAN TRỌNG:
- Nếu đồng thuận với Consensus thì PHẢI giải thích tại sao chấp nhận thỏa hiệp (ví dụ: "Tôi vẫn thấy tốt, nhưng đồng ý HOLD vì lo ngại rủi ro thị trường mà Valuation đã chỉ ra").
- KHÔNG ĐƯỢC copy nguyên văn lời của Orchestrator.
- TOÀN BỘ câu trả lời phải là TIẾNG VIỆT.

debate_orchestrator: PHẢI đưa ra "FINAL_CONSENSUS:" với JSON kết quả cuối cùng.
"""
            else:
                return f"""

 🎯 ROUND {round_num} - DEBATE & CRITIQUE cho mã {ticker}{user_intent}
{prev_context}

⚠️ QUAN TRỌNG:
- Đây là vòng TRANH LUẬN. Đừng vội đồng ý với "Kết quả round trước" nếu bạn thấy chưa thuyết phục.
- Hãy BẢO VỆ quan điểm chuyên môn của bạn (Sentiment/Valuation/Fundamental) trừ khi có bằng chứng phản bác cực mạnh.
- Nếu bạn là Valuation Agent và thấy rủi ro cao, hãy tiếp tục cảnh báo.
- Nếu bạn là Fundamental Agent và thấy tiềm năng tốt, hãy tiếp tục bảo vệ.
- TOÀN BỘ câu trả lời phải là TIẾNG VIỆT.

1. **READ & ANALYZE:** Đọc kỹ opinions của các agents khác từ round trước

2. **EVALUATE YOUR STANCE:**
   - Nếu ĐỒNG Ý với consensus → Giữ nguyên hoặc điều chỉ nhẹ opinion
   - Nếu PHẢN ĐỐI → Cần bằng chứng mạnh mẽ để phản biện

3. **TOOL USAGE STRATEGY (Critical):**
   ✅ DO: Gọi tool với TARGETED QUERY khi cần bằng chứng mới
      Example: "Agent nói P/E cao = đắt, tôi nghi ngờ" 
      → Call: analyze_fundamental(ticker, "Hợp đồng AI mới và tiềm năng tăng trưởng đột phá 2024-2025")
   
   ❌ DON'T: Gọi lại tool với câu hỏi tổng quát đã dùng Round 1
      Example: "Phân tích toàn diện {ticker}" ← Waste of resources
   
   ℹ️ PRINCIPLE: Sử dụng data Round 1 làm nền tảng, chỉ tìm kiếm thông tin MỚI khi thực sự cần

4. **BUILD YOUR ARGUMENT:**
   - Cite specific data points from previous analyses
   - If calling tool, explain WHY you need this NEW information
   - Present clear logical reasoning

5. **ORCHESTRATOR:** Check for consensus after all agents respond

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
        # ------------------------------------------------------------------ #
        # 1) Thu thập thông tin từ debate_history (chỉ dùng opinions của 3 agents)
        # ------------------------------------------------------------------ #
        final_response = self._get_fallback_response()
        agent_contributions = []

        # Lưu reasoning từ FINAL_CONSENSUS (nếu có) nhưng KHÔNG tin các số trong đó
        consensus_reasoning = None
        for msg in reversed(all_messages):
            content = getattr(msg, "content", "")
            if isinstance(content, str) and "FINAL_CONSENSUS" in content:
                parsed = self._extract_json(content)
                if parsed and isinstance(parsed, dict):
                    consensus_reasoning = parsed.get("reasoning")
                break

        # Lấy round cuối (thường là round đạt convergence)
        last_round = debate_history[-1] if debate_history else None

        if last_round and last_round.opinions:
            opinions = list(last_round.opinions.values())

            # Actions & confidences cho consensus logic
            actions = [op.action for op in opinions]
            action_counts = Counter(actions)
            majority_action, majority_count = action_counts.most_common(1)[0]

            # Xác định consensus_score (theo ORCHESTRATOR_SYSTEM_MESSAGE)
            #  - 3/3 cùng action → 1.0
            #  - 2/3 cùng action → 0.67
            #  - conflict khác → 0.33
            unique_actions = len(action_counts)
            total_agents = len(opinions)

            if unique_actions == 1 and total_agents == 3:
                consensus_score = 1.0
            elif majority_count >= 2:
                consensus_score = 0.67
            else:
                consensus_score = 0.33

            # Xác định final_action:
            #  - Ưu tiên consensus_action nếu đã lưu
            #  - Nếu không, dùng majority_action
            final_action = last_round.consensus_action or majority_action

            # Tập opinion theo final_action (cho tính confidence & weight)
            majority_ops = [op for op in opinions if op.action == final_action]

            # ---------------- CONFIDENCE (deterministic) ---------------- #
            if consensus_score == 1.0:
                # UNANIMOUS: dùng average(3) + 0.1 (bonus), theo ORCHESTRATOR_SYSTEM_MESSAGE
                base_conf = sum(op.confidence for op in opinions) / total_agents
                final_conf = min(1.0, base_conf + 0.1)
            elif consensus_score == 0.67 and majority_ops:
                # 2/3 majority: average(2 majority) * 0.9
                base_conf = sum(op.confidence for op in majority_ops) / len(majority_ops)
                final_conf = max(0.0, min(1.0, base_conf * 0.9))
            else:
                # Mâu thuẫn: ưu tiên agent có confidence cao nhất, confidence - 0.2 (penalty)
                strongest = max(opinions, key=lambda o: o.confidence)
                final_action = strongest.action
                final_conf = max(0.0, min(1.0, strongest.confidence - 0.2))

            # ---------------- TARGET WEIGHT (deterministic) ------------- #
            # Base = average(3 target_weights), rồi nhân hệ số theo consensus_score
            base_weight = sum(op.target_weight for op in opinions) / total_agents
            if consensus_score == 1.0:
                adj_weight = base_weight * 1.1
            elif consensus_score == 0.67:
                adj_weight = base_weight * 0.9
            else:
                adj_weight = base_weight * 0.7
            final_weight = max(0.0, min(0.30, adj_weight))

            # ---------------- RISK LEVEL (deterministic) ---------------- #
            # - Nếu có agent nào HIGH → HIGH
            # - Nếu >=2 MEDIUM → MEDIUM
            # - Chỉ LOW khi cả 3 LOW, còn lại mặc định MEDIUM
            risk_levels = [op.risk_level for op in opinions]
            if "HIGH" in risk_levels:
                final_risk = "HIGH"
            else:
                med_count = risk_levels.count("MEDIUM")
                low_count = risk_levels.count("LOW")
                if low_count == total_agents:
                    final_risk = "LOW"
                elif med_count >= 2:
                    final_risk = "MEDIUM"
                else:
                    # Trường hợp lẫn lộn LOW/MEDIUM → bảo thủ MEDIUM
                    final_risk = "MEDIUM"

            # ---------------- Reasoning ---------------- #
            if consensus_reasoning:
                final_reasoning = consensus_reasoning
            else:
                # Ghép 2 reasoning đầu tiên cho hành động final_action
                same_action_ops = [op for op in majority_ops] or opinions
                reasonings = [op.reasoning for op in same_action_ops if op.reasoning]
                combined_reasoning = " | ".join(reasonings[:2]) if reasonings else ""
                final_reasoning = f"[Multi-Round Consensus] {combined_reasoning}".strip()

            final_response = {
                "action": final_action,
                "confidence": float(final_conf),
                "target_weight": float(final_weight),
                "reasoning": final_reasoning,
                "risk_level": final_risk,
            }

        # Đảm bảo fundamental_score (nếu có trong JSON) luôn nhất quán với key_score_components
        final_response = _recalculate_fundamental_score_if_needed(final_response)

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

    def run_analysis(self, ticker: str, question: str = None) -> ConsensusResult:
        """
        Chạy phân tích cho một mã chứng khoán (sync wrapper).

        Sử dụng RoundRobinGroupChat để debate giữa các agents.
        """
        try:
            return asyncio.run(self.run_analysis_async(ticker, question))
        except RuntimeError:
            # Event loop đang chạy - dùng thread
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future = pool.submit(asyncio.run, self.run_analysis_async(ticker, question))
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
    return await debate_system.run_analysis_async(
        ticker=ticker,
        question=None,
        max_turns_per_round=max_turns_per_round,
    )
