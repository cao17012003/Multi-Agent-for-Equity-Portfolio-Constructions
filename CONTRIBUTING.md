# Contributing to Autogen AlphaAgents

Cảm ơn bạn đã quan tâm đến việc đóng góp cho Autogen AlphaAgents! Tài liệu này sẽ hướng dẫn bạn qua quy trình đóng góp.

## Code of Conduct

Bằng việc tham gia dự án này, bạn đồng ý tuân thủ các nguyên tắc sau:
- Tôn trọng tất cả các thành viên trong cộng đồng
- Xây dựng môi trường thân thiện và chuyên nghiệp
- Chấp nhận phản hồi mang tính xây dựng
- Tập trung vào những gì tốt nhất cho cộng đồng

## Cách đóng góp

### Báo cáo lỗi (Bug Reports)

Trước khi tạo bug report, vui lòng:
1. Kiểm tra [Issues](https://github.com/yourusername/autogen-alphaagents/issues) để xem lỗi đã được báo cáo chưa
2. Sử dụng template bug report khi tạo issue mới
3. Cung cấp thông tin chi tiết:
   - Phiên bản Python
   - Hệ điều hành
   - Các bước tái hiện lỗi
   - Log files liên quan
   - Screenshots (nếu có)

### Đề xuất tính năng (Feature Requests)

Để đề xuất tính năng mới:
1. Mở một Issue với label `enhancement`
2. Mô tả rõ ràng:
   - Vấn đề hiện tại
   - Giải pháp đề xuất
   - Các phương án thay thế (nếu có)
   - Ví dụ sử dụng

### Pull Requests

#### Quy trình tạo PR

1. **Fork repository**
   ```bash
   git clone https://github.com/yourusername/autogen-alphaagents.git
   cd autogen-alphaagents
   ```

2. **Tạo branch mới**
   ```bash
   git checkout -b feature/your-feature-name
   # hoặc
   git checkout -b fix/your-bugfix-name
   ```

3. **Commit changes**
   ```bash
   git add .
   git commit -m "feat: add new feature X"
   ```

4. **Push lên fork**
   ```bash
   git push origin feature/your-feature-name
   ```

5. **Tạo Pull Request** trên GitHub

#### Commit Message Convention

Sử dụng [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>

<footer>
```

**Types:**
- `feat`: Tính năng mới
- `fix`: Sửa lỗi
- `docs`: Chỉ thay đổi documentation
- `style`: Code formatting, không ảnh hưởng logic
- `refactor`: Refactor code
- `test`: Thêm hoặc sửa tests
- `chore`: Thay đổi build process, tools

**Examples:**
```
feat(agents): add new ML predictor v4 model

- Implement ensemble model with 5 base learners
- Add hyperparameter tuning with Optuna
- Improve F1 score from 0.72 to 0.85

Closes #123
```

```
fix(datafeed): handle missing price data gracefully

- Add fallback to yfinance when vnstock fails
- Log warnings for missing data points
- Return None instead of raising exception

Fixes #456
```

#### Code Style

**Python Code:**
- Tuân thủ [PEP 8](https://pep8.org/)
- Sử dụng `black` formatter:
  ```bash
  black src/ scripts/ tests/
  ```
- Type hints cho functions:
  ```python
  def fetch_price(ticker: str, days: int = 365) -> pd.DataFrame:
      """Fetch price data for ticker."""
      pass
  ```

**Documentation:**
- Docstrings cho tất cả public functions/classes
- Sử dụng Google style docstrings:
  ```python
  def analyze_ticker(ticker: str, risk_profile: str = "moderate") -> dict:
      """Analyze a ticker using multi-agent debate.

      Args:
          ticker: Stock ticker symbol (e.g., "FPT")
          risk_profile: Risk profile - "conservative", "moderate", or "aggressive"

      Returns:
          Dictionary containing analysis results with keys:
          - recommendation: BUY/HOLD/SELL
          - confidence: 0-1 confidence score
          - reasoning: Explanation text

      Raises:
          ValueError: If ticker is invalid
          APIError: If external API fails
      """
      pass
  ```

**Testing:**
- Viết tests cho code mới
- Đảm bảo coverage >= 80%
- Run tests trước khi commit:
  ```bash
  pytest tests/ --cov=src
  ```

#### Review Process

Tất cả PRs cần:
1. ✅ Pass CI/CD checks (tests, linting)
2. ✅ Code review từ ít nhất 1 maintainer
3. ✅ Documentation đầy đủ
4. ✅ No merge conflicts

## Development Setup

### Prerequisites
- Python 3.11+
- PostgreSQL 13+
- Redis 6+
- Docker & Docker Compose

### Local Development

1. **Clone & setup**
   ```bash
   git clone https://github.com/yourusername/autogen-alphaagents.git
   cd autogen-alphaagents
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   pip install -r requirements-dev.txt  # Development dependencies
   ```

2. **Setup pre-commit hooks**
   ```bash
   pre-commit install
   ```

3. **Run tests**
   ```bash
   pytest tests/
   ```

4. **Start services locally**
   ```bash
   docker-compose up -d postgres redis qdrant
   uvicorn src.services.api_gateway:app --reload
   ```

### Development Tools

**Recommended VSCode Extensions:**
- Python
- Pylance
- autopep8
- GitLens
- Docker

**Useful commands:**
```bash
# Format code
black src/ scripts/ tests/

# Lint code
flake8 src/ scripts/ tests/

# Type checking
mypy src/

# Run specific test
pytest tests/test_agents.py::test_sentiment_agent -v

# Generate coverage report
pytest --cov=src --cov-report=html tests/
open htmlcov/index.html
```

## Project Structure

```
src/
├── agents/           # Multi-agent system
├── services/         # Microservices
├── datafeed/         # Data adapters
├── rag/             # RAG pipeline
├── backtest/        # Backtesting engine
├── news/            # News collection
├── llm/             # LLM integrations
└── utils/           # Utilities

scripts/             # Utility scripts
tests/               # Test suite
docs/                # Documentation
docker/              # Docker configs
```

## Areas for Contribution

### High Priority
- [ ] Improve ML model accuracy (current F1: 0.75, target: 0.85)
- [ ] Add more data sources (e.g., Vietstock, SSI API)
- [ ] Optimize RAG pipeline performance
- [ ] Add real-time trading integration
- [ ] Mobile app development

### Medium Priority
- [ ] Enhance backtesting metrics
- [ ] Add more technical indicators
- [ ] Improve news sentiment analysis
- [ ] Dashboard UI/UX improvements
- [ ] Multi-language support

### Good First Issues
- [ ] Fix typos in documentation
- [ ] Add unit tests for existing code
- [ ] Improve error messages
- [ ] Add logging to functions
- [ ] Update dependencies

## Questions?

Nếu có thắc mắc:
- 📧 Email: your.email@example.com
- 💬 GitHub Discussions: [Link](https://github.com/yourusername/autogen-alphaagents/discussions)
- 🐛 Issues: [Link](https://github.com/yourusername/autogen-alphaagents/issues)

## License

Bằng việc đóng góp, bạn đồng ý rằng contributions của bạn sẽ được cấp phép dưới MIT License.

---

Cảm ơn bạn đã đóng góp cho Autogen AlphaAgents! 🎉
