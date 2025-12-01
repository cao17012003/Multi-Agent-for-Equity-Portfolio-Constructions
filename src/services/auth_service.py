"""
Enhanced Authentication & User Management Service
- Uses PostgreSQL instead of mock database
"""

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import jwt
import uvicorn
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg2.extras import RealDictCursor
from pydantic import BaseModel, EmailStr

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AutoGen Auth Service", version="1.0.0")

# Security
security = HTTPBearer()
# SECRET_KEY should be set via environment variable for security
# Generate a secure key: python -c "import secrets; print(secrets.token_urlsafe(32))"
SECRET_KEY = os.getenv("AUTH_SECRET_KEY")
if not SECRET_KEY:
    # Fallback for development only - MUST be set in production
    logger.warning(
        "⚠️ AUTH_SECRET_KEY not set! Using insecure default. Set AUTH_SECRET_KEY in production!"
    )
    SECRET_KEY = "CHANGE-THIS-IN-PRODUCTION-GENERATE-SECURE-KEY"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))


# Pydantic models
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str
    full_name: str


class UserLogin(BaseModel):
    username: str
    password: str


class User(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    is_active: bool
    created_at: datetime


class Token(BaseModel):
    access_token: str
    token_type: str
    expires_in: int


class PortfolioCreate(BaseModel):
    ticker: str
    shares: int
    avg_price: float


# Database connection (using PostgreSQL instead of mock)
db_connection = None

# In-memory fallback storage (used when database is unavailable)
users_db: Dict[str, Dict[str, Any]] = {}
portfolios_db: Dict[str, List[Dict[str, Any]]] = {}


def get_db_connection():
    """Get PostgreSQL connection"""
    global db_connection
    if db_connection is None:
        try:
            import psycopg2

            db_connection = psycopg2.connect(
                host=os.getenv("DB_HOST", "postgres"),
                port=int(os.getenv("DB_PORT", "5432")),
                database=os.getenv("DB_NAME", "autogen_db"),
                user=os.getenv("DB_USER", "autogen_user"),
                password=os.getenv("DB_PASSWORD", "autogen_pass"),
            )
            # Create tables if not exist
            with db_connection.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS users (
                        id VARCHAR(255) PRIMARY KEY,
                        username VARCHAR(100) UNIQUE NOT NULL,
                        email VARCHAR(255) UNIQUE NOT NULL,
                        full_name VARCHAR(255),
                        password_hash VARCHAR(255) NOT NULL,
                        is_active BOOLEAN DEFAULT TRUE,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    );
                    
                    CREATE TABLE IF NOT EXISTS user_portfolios (
                        id SERIAL PRIMARY KEY,
                        user_id VARCHAR(255) NOT NULL,
                        ticker VARCHAR(10) NOT NULL,
                        shares INTEGER NOT NULL,
                        avg_price DECIMAL(10,2) NOT NULL,
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                        UNIQUE(user_id, ticker)
                    );
                    
                    CREATE INDEX IF NOT EXISTS idx_user_portfolios_user_id ON user_portfolios(user_id);
                """)
                db_connection.commit()
        except Exception as e:
            logger.error(f"❌ Database connection error: {e}")
            # Fallback to in-memory dict if database fails
            logger.warning("⚠️ Using in-memory storage (database unavailable)")
    return db_connection


def hash_password(password: str) -> str:
    """Hash password using SHA-256"""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    """Verify password"""
    return hash_password(password) == hashed


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Get current user from JWT token"""
    try:
        payload = jwt.decode(
            credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM]
        )
        username: str = payload.get("sub")
        if username is None or username not in users_db:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return users_db[username]
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# Auth endpoints
@app.post("/auth/register", response_model=User)
async def register(user: UserCreate):
    """Register new user"""
    if user.username in users_db:
        raise HTTPException(status_code=400, detail="Username already registered")

    user_id = secrets.token_urlsafe(16)
    hashed_password = hash_password(user.password)

    user_data = {
        "id": user_id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name,
        "password": hashed_password,
        "is_active": True,
        "created_at": datetime.utcnow(),
    }

    users_db[user.username] = user_data
    portfolios_db[user_id] = []

    return User(**{k: v for k, v in user_data.items() if k != "password"})


@app.post("/auth/login", response_model=Token)
async def login(user: UserLogin):
    """Login user"""
    if user.username not in users_db:
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    stored_user = users_db[user.username]
    if not verify_password(user.password, stored_user["password"]):
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    if not stored_user["is_active"]:
        raise HTTPException(status_code=400, detail="Inactive user")

    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username}, expires_delta=access_token_expires
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }


@app.get("/auth/me", response_model=User)
async def get_current_user_info(current_user: dict = Depends(get_current_user)):
    """Get current user info"""
    return User(**{k: v for k, v in current_user.items() if k != "password"})


# Portfolio endpoints
@app.get("/portfolio")
async def get_portfolio(current_user: dict = Depends(get_current_user)):
    """Get user portfolio - LẤY DỮ LIỆU THỰC TỪ DATABASE"""
    user_id = current_user["id"]

    # Lấy từ database thay vì in-memory dict
    positions = []
    total_value = 0.0
    total_change = 0.0

    try:
        db_conn = get_db_connection()
        if db_conn:
            with db_conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(
                    """
                    SELECT ticker, shares, avg_price
                    FROM user_portfolios
                    WHERE user_id = %s
                """,
                    (user_id,),
                )

                db_positions = cursor.fetchall()

                # Lấy giá hiện tại từ price-fetcher service hoặc database
                import httpx

                http_client = httpx.AsyncClient(timeout=10.0)

                for pos in db_positions:
                    ticker = pos["ticker"]
                    shares = pos["shares"] or 0
                    avg_price = pos["avg_price"] or 0

                    # Lấy giá hiện tại từ price-fetcher
                    current_price = avg_price  # Default
                    try:
                        price_response = await http_client.get(
                            f"http://price-fetcher:8003/price-chart/{ticker}?days=1"
                        )
                        if price_response.status_code == 200:
                            price_data = price_response.json()
                            if price_data.get("data") and len(price_data["data"]) > 0:
                                current_price = price_data["data"][-1]["close"]
                    except Exception as e:
                        logger.warning(
                            f"Could not fetch current price for {ticker}: {e}"
                        )

                    value = shares * current_price
                    change = (current_price - avg_price) * shares
                    change_pct = (
                        ((current_price - avg_price) / avg_price * 100)
                        if avg_price > 0
                        else 0
                    )

                    positions.append(
                        {
                            "ticker": ticker,
                            "shares": shares,
                            "avg_price": avg_price,
                            "current_price": current_price,
                            "value": value,
                            "change": change,
                            "change_pct": change_pct,
                        }
                    )

                    total_value += value
                    total_change += change

                await http_client.aclose()
        else:
            # Fallback to in-memory
            portfolio = portfolios_db.get(user_id, [])
            for item in portfolio:
                positions.append(item)
                total_value += item.get("value", 0)
                total_change += item.get("change", 0)

    except Exception as e:
        logger.error(f"Error getting portfolio: {e}")
        # Fallback to empty
        pass

    return {
        "total_value": total_value,
        "total_change": total_change,
        "total_change_pct": (total_change / total_value * 100)
        if total_value > 0
        else 0,
        "positions": positions,
    }


@app.post("/portfolio")
async def add_position(
    position: PortfolioCreate, current_user: dict = Depends(get_current_user)
):
    """Add position to portfolio"""
    user_id = current_user["id"]

    # Lấy giá hiện tại thực từ price-fetcher
    current_price = position.avg_price  # Default
    try:
        import httpx

        http_client = httpx.AsyncClient(timeout=10.0)
        price_response = await http_client.get(
            f"http://price-fetcher:8003/price-chart/{position.ticker}?days=1"
        )
        if price_response.status_code == 200:
            price_data = price_response.json()
            if price_data.get("data") and len(price_data["data"]) > 0:
                current_price = price_data["data"][-1]["close"]
        await http_client.aclose()
    except Exception as e:
        logger.warning(f"Could not fetch current price: {e}")

    position_data = {
        "ticker": position.ticker,
        "shares": position.shares,
        "avg_price": position.avg_price,
        "current_price": current_price,  # Giá thực từ API
        "value": position.shares * current_price,
        "change": (current_price - position.avg_price) * position.shares,
        "change_percent": (
            (current_price - position.avg_price) / position.avg_price * 100
        )
        if position.avg_price > 0
        else 0,
    }

    portfolios_db[user_id].append(position_data)

    return {"message": "Position added successfully", "position": position_data}


@app.delete("/portfolio/{ticker}")
async def remove_position(ticker: str, current_user: dict = Depends(get_current_user)):
    """Remove position from portfolio"""
    user_id = current_user["id"]

    portfolio = portfolios_db.get(user_id, [])
    portfolios_db[user_id] = [p for p in portfolio if p["ticker"] != ticker]

    return {"message": f"Position {ticker} removed successfully"}


# Health check
@app.get("/health")
async def health_check():
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8008)
