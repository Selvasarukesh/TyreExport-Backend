# main.py - FastAPI Backend (Updated for Python 3.14)
from fastapi import FastAPI, Depends, HTTPException, status, Body, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean, ForeignKey, Enum as SQLEnum, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from pydantic import BaseModel, EmailStr, Field, validator
from datetime import datetime, timedelta
from typing import Optional, List
import jwt
import enum
from passlib.context import CryptContext
import os
from dotenv import load_dotenv
from fastapi.responses import FileResponse
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle
from io import BytesIO

load_dotenv()

# Database Configuration
#DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://tyre_admin:admin123@localhost:5432/tyre_export_db")
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://tyre_admin:admin123@tyre-export-db.clgmiqqo2qy6.eu-north-1.rds.amazonaws.com:5432/postgres")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Security
SECRET_KEY = os.getenv("SECRET_KEY", "09d25e094faa6ca2556c818166b7a9563b93f7099f6f0f4caa6cf63b88e8d3e7")
ALGORITHM = "HS256"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# Enums
class TyreType(str, enum.Enum):
    BIKE = "bike"
    CAR = "car"
    OTHERS = "others"

class StockStage(str, enum.Enum):
    RAW = "raw"
    CUT = "cut"
    EXPORTED = "exported"

class TransactionType(str, enum.Enum):
    INFLOW = "inflow"
    OUTFLOW = "outflow"

class GSTStatus(str, enum.Enum):
    CALCULATED = "calculated"
    FILED = "filed"
    RECEIVED = "received"

class ExportStatus(str, enum.Enum):
    EXPORT_INITIATED = "export_initiated"
    STOCK_RECEIVED_AND_VALIDATED = "stock_received_and_validated"
    PAYMENT_PENDING_EXCLUDING_GST = "payment_pending_excluding_gst"
    PAYMENT_RECEIVED_EXCLUDING_GST = "payment_received_excluding_gst"
    GST_FILING_PENDING = "gst_filing_pending"
    GST_SUBMITTED = "gst_submitted"
    AWAITING_SELLER_SETTLEMENT = "awaiting_seller_settlement"
    GST_PAYMENT_RECEIVED = "gst_payment_received"
    EXPORT_COMPLETED = "export_completed"
    # Legacy statuses kept for backward-compatibility with existing rows
    IN_PROGRESS = "in_progress"
    SUCCESSFULLY_EXPORTED = "successfully_exported"

# Database Models
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Agent(Base):
    __tablename__ = "agents"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    phone = Column(String)
    allocated_funds = Column(Float, default=0)
    used_amount = Column(Float, default=0)
    balance = Column(Float, default=0)
    outstanding = Column(Float, default=0)
    last_transaction_date = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    purchases = relationship("TyrePurchase", back_populates="agent")

class TyrePurchase(Base):
    __tablename__ = "tyre_purchases"
    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(Integer, ForeignKey("agents.id"))
    tyre_type = Column(
        SQLEnum(
            TyreType,
            values_callable=lambda enum: [e.value for e in enum],
            name="tyre_type_enum",
        )
    )
    tyre_count = Column(Integer, default=0)
    weight = Column(Float)
    price_per_kg = Column(Float)
    total_value = Column(Float)
    purchase_date = Column(DateTime, default=datetime.utcnow)
    
    agent = relationship("Agent", back_populates="purchases")

class Stock(Base):
    __tablename__ = "stock"
    id = Column(Integer, primary_key=True, index=True)
    tyre_type = Column(
        SQLEnum(
            TyreType,
            values_callable=lambda enum: [e.value for e in enum],
            name="tyre_type_enum",
        )
    )
    stage = Column(
        SQLEnum(
            StockStage,
            values_callable=lambda enum: [e.value for e in enum],
            name="stock_stage_enum",
        )
    )
    weight = Column(Float)
    value = Column(Float)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Processing(Base):
    __tablename__ = "processing"
    id = Column(Integer, primary_key=True, index=True)
    weight_processed = Column(Float)
    cutting_cost_per_kg = Column(Float)
    loading_cost_per_kg = Column(Float)
    transport_cost_per_kg = Column(Float)
    total_cost = Column(Float)
    processing_date = Column(DateTime, default=datetime.utcnow)

class Export(Base):
    __tablename__ = "exports"
    id = Column(Integer, primary_key=True, index=True)
    export_date = Column(DateTime)
    vehicle_number = Column(String)
    weight = Column(Float)
    price_per_kg = Column(Float)
    taxable_amount = Column(Float)
    gst_percentage = Column(Float, default=5.0)
    gst_amount = Column(Float)
    total_invoice = Column(Float)
    loading_cost = Column(Float, default=0)
    transport_cost = Column(Float, default=0)
    total_export_cost = Column(Float, default=0)
    seller_paid_amount = Column(Float, default=0)
    export_status = Column(
        SQLEnum(
            ExportStatus,
            values_callable=lambda enum: [e.value for e in enum],
            name="export_status_enum",
        ),
        default=ExportStatus.EXPORT_INITIATED,
    )
    gst_status = Column(
        SQLEnum(
            GSTStatus,
            values_callable=lambda enum: [e.value for e in enum],
            name="gst_status_enum",
        ),
        default=GSTStatus.CALCULATED,
    )
    gst_filing_date = Column(DateTime, nullable=True)
    gst_receipt_number = Column(String, nullable=True)
    gst_collection_date = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    # Workflow-related fields
    actual_amount = Column(Float, nullable=True)
    status_comment = Column(String, nullable=True)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True, index=True)
    transaction_date = Column(DateTime, default=datetime.utcnow)
    # transaction_type = Column(SQLEnum(TransactionType))
    transaction_type = Column(
    SQLEnum(
        TransactionType,
        values_callable=lambda enum: [e.value for e in enum],
        name="transaction_type_enum"
     )
    )

    category = Column(String)
    amount = Column(Float)
    description = Column(String)
    balance_after = Column(Float)
    reference_id = Column(Integer, nullable=True)
    reference_type = Column(String, nullable=True)

class Financial(Base):
    __tablename__ = "financials"
    id = Column(Integer, primary_key=True, index=True)
    total_investment = Column(Float, default=0)
    current_capital = Column(Float, default=0)
    total_revenue = Column(Float, default=0)
    total_expenses = Column(Float, default=0)
    agent_purchase_amount = Column(Float, default=0)
    net_profit = Column(Float, default=0)
    gst_pending = Column(Float, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

# Pydantic Models
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class AgentCreate(BaseModel):
    name: str
    phone: str
    allocated_funds: float = Field(ge=0)

class AgentUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    allocated_funds: Optional[float] = Field(None, ge=0)

class AgentResponse(BaseModel):
    id: int
    name: str
    phone: str
    allocated_funds: float
    used_amount: float
    balance: float
    outstanding: float
    last_transaction_date: Optional[datetime] = None
    
    class Config:
        from_attributes = True

class TyreDetailItem(BaseModel):
    tyre_type: TyreType
    tyre_count: int = Field(ge=0)
    weight: float = Field(gt=0)
    price_per_kg: float = Field(gt=0)

    @validator("tyre_type", pre=True)
    def normalize_tyre_type(cls, v):
        if isinstance(v, str):
            try:
                return TyreType(v.lower())
            except ValueError:
                raise ValueError(f"Invalid tyre_type: {v}")
        if isinstance(v, TyreType):
            return v
        raise ValueError("tyre_type must be a string or TyreType")

class TyrePurchaseCreate(BaseModel):
    agent_id: int
    tyre_details: List[TyreDetailItem]

class TyrePurchaseCreateLegacy(BaseModel):
    agent_id: int
    tyre_type: TyreType
    weight: float = Field(gt=0)
    price_per_kg: float = Field(gt=0)

    @validator("tyre_type", pre=True)
    def normalize_tyre_type(cls, v):
        if isinstance(v, str):
            try:
                return TyreType(v.lower())
            except ValueError:
                raise ValueError(f"Invalid tyre_type: {v}")
        if isinstance(v, TyreType):
            return v
        raise ValueError("tyre_type must be a string or TyreType")

class ExportCreate(BaseModel):
    export_date: datetime
    vehicle_number: str
    weight: float = Field(gt=0)
    price_per_kg: float = Field(gt=0)
    gst_percentage: float = Field(default=5.0, ge=0)
    loading_cost: float = Field(default=0, ge=0)
    transport_cost: float = Field(default=0, ge=0)

class GSTFilingRequest(BaseModel):
    export_id: int
    filing_date: datetime
    receipt_number: str

class GSTCollectionRequest(BaseModel):
    export_id: int
    collection_date: datetime

class ExportWorkflowUpdate(BaseModel):
    actual_amount: float = Field(gt=0)
    comment: Optional[str] = None

class PaymentReceivedRequest(BaseModel):
    comment: Optional[str] = None

class GSTFilingSubmitRequest(BaseModel):
    gst_receipt_number: str
    comment: Optional[str] = None

class GSTPaymentReceivedRequest(BaseModel):
    gst_amount: Optional[float] = None  # If not provided, uses export's gst_amount
    comment: Optional[str] = None

class ExportResponse(BaseModel):
    id: int
    export_date: datetime
    vehicle_number: str
    weight: float
    price_per_kg: float
    taxable_amount: float
    gst_percentage: float
    gst_amount: float
    total_invoice: float
    loading_cost: float
    transport_cost: float
    total_export_cost: float
    export_status: ExportStatus
    gst_status: GSTStatus
    seller_paid_amount: float
    actual_amount: Optional[float] = None
    status_comment: Optional[str] = None
    
    class Config:
        from_attributes = True

class TransactionResponse(BaseModel):
    id: int
    transaction_date: datetime
    transaction_type: TransactionType
    category: str
    amount: float
    description: str
    balance_after: float
    
    class Config:
        from_attributes = True


class TransactionCreate(BaseModel):
    transaction_date: Optional[datetime] = None
    transaction_type: TransactionType
    category: str
    amount: float
    description: Optional[str] = None

class StockResponse(BaseModel):
    tyre_type: TyreType
    stage: StockStage
    weight: float
    value: float
    
    class Config:
        from_attributes = True

class FinancialResponse(BaseModel):
    total_investment: float
    current_capital: float
    total_revenue: float
    total_expenses: float
    agent_purchase_amount: float
    agent_allocated_total: float
    agent_balance_total: float
    agent_outstanding_total: float
    net_profit: float
    gst_pending: float
    
    class Config:
        from_attributes = True

# Create tables
Base.metadata.create_all(bind=engine)

# FastAPI App
app = FastAPI(title="Tyre Export Management System", version="1.0.0")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200", "http://localhost:4000", "https://d1dvtwxf9odn69.cloudfront.net", "http://tyre-export-ui.s3-website.eu-north-1.amazonaws.com"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Database dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Authentication functions
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(hours=24))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security), db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(status_code=401, detail="Invalid authentication")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.JWTError:
        raise HTTPException(status_code=401, detail="Invalid authentication")
    
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user

# API Endpoints
@app.get("/")
def read_root():
    return {"message": "Tyre Export Management System API", "version": "1.0.0"}

@app.post("/api/auth/register", response_model=Token)
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed_password = get_password_hash(user.password)
    new_user = User(username=user.username, email=user.email, hashed_password=hashed_password)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    # Initialize financial record if doesn't exist
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.commit()
    
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/api/auth/login", response_model=Token)
def login(user: UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if not db_user or not verify_password(user.password, db_user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/api/agents", response_model=AgentResponse)
def create_agent(agent: AgentCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    new_agent = Agent(
        name=agent.name,
        phone=agent.phone,
        allocated_funds=agent.allocated_funds,
        balance=agent.allocated_funds
    )
    db.add(new_agent)
    
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
    
    financial.current_capital -= agent.allocated_funds
    
    transaction = Transaction(
        transaction_type=TransactionType.OUTFLOW.value,
        category="Agent Allocation",
        amount=agent.allocated_funds,
        description=f"Initial allocation to {agent.name}",
        balance_after=financial.current_capital
    )
    db.add(transaction)
    
    db.commit()
    db.refresh(new_agent)
    return new_agent

@app.get("/api/agents", response_model=List[AgentResponse])
def get_agents(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Agent).all()

@app.get("/api/agents/{agent_id}", response_model=AgentResponse)
def get_agent(agent_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent

@app.put("/api/agents/{agent_id}/allocate")
def allocate_funds(
    agent_id: int,
    amount: Optional[float] = Body(None, embed=True),
    amount_q: Optional[float] = Query(None, alias="amount"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Accept amount from JSON body or query param. Prefer body when provided.
    amt = amount if amount is not None else amount_q
    if amt is None:
        raise HTTPException(status_code=400, detail="`amount` is required in body or query string")
    agent = db.query(Agent).filter(Agent.id == agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    # Increase total allocated funds
    agent.allocated_funds += amt

    # First, settle any outstanding amount for the agent
    try:
        outstanding = float(agent.outstanding or 0)
    except Exception:
        outstanding = 0.0

    if outstanding > 0:
        pay = min(outstanding, amt)
        agent.outstanding = outstanding - pay
        remaining = amt - pay
    else:
        remaining = amt

    # Add any remaining allocation to available balance
    agent.balance += remaining

    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.flush()
    
    financial.current_capital -= amt

    transaction = Transaction(
        transaction_type=TransactionType.OUTFLOW.value,
        category="Agent Allocation",
        amount=amt,
        description=f"Additional allocation to {agent.name} (paid outstanding: {round(min(outstanding, amt),2)})",
        balance_after=financial.current_capital
    )
    db.add(transaction)
    
    db.commit()
    return {"message": "Funds allocated successfully", "agent_id": agent.id, "allocated_amount": amt, "new_balance": agent.balance}

@app.post("/api/purchases")
def create_purchase(purchase: TyrePurchaseCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    agent = db.query(Agent).filter(Agent.id == purchase.agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    
    total_purchase_value = 0
    purchase_records = []
    
    # Process each tyre type in the purchase
    for tyre_detail in purchase.tyre_details:
        total_value = tyre_detail.weight * tyre_detail.price_per_kg
        total_purchase_value += total_value
        
        # Create purchase record
        new_purchase = TyrePurchase(
            agent_id=purchase.agent_id,
            tyre_type=tyre_detail.tyre_type,
            tyre_count=tyre_detail.tyre_count,
            weight=tyre_detail.weight,
            price_per_kg=tyre_detail.price_per_kg,
            total_value=total_value
        )
        purchase_records.append(new_purchase)
        db.add(new_purchase)
        # flush so we get the new_purchase.id available before commit
        db.flush()
        
        # Update stock
        stock = db.query(Stock).filter(
            Stock.tyre_type == tyre_detail.tyre_type,
            Stock.stage == StockStage.RAW
        ).first()
        
        if stock:
            stock.weight += tyre_detail.weight
            stock.value += total_value
        else:
            stock = Stock(
                tyre_type=tyre_detail.tyre_type,
                stage=StockStage.RAW,
                weight=tyre_detail.weight,
                value=total_value
            )
            db.add(stock)
    
    # Update agent funds
    if agent.balance >= total_purchase_value:
        agent.balance -= total_purchase_value
    else:
        agent.outstanding += (total_purchase_value - agent.balance)
        agent.balance = 0
    
    agent.used_amount += total_purchase_value
    agent.last_transaction_date = datetime.utcnow()
    
    # Update financial records: Track agent purchases separately
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.flush()
    
    # Tyre purchases are deducted from agent's allocated funds (agent.balance)
    # NOT from company capital/current_capital. Track separately in agent_purchase_amount.
    financial.agent_purchase_amount += total_purchase_value
    
    db.commit()
    # After commit, generate and save invoice PDFs for each purchase record
    generated = []
    try:
        # Generate a single combined invoice for this purchase batch (all tyre types included)
        try:
            path = _purchase_invoice_path(purchase_records[0].id)
            # call helper to create combined PDF
            def _generate_batch(p_list):
                buffer = BytesIO()
                c = canvas.Canvas(buffer, pagesize=A4)
                width, height = A4

                c.setFont("Helvetica-Bold", 14)
                c.drawCentredString(width / 2, height - 30 * mm, "SRINIVASA VALGANAISING WORKS & TYRES")

                # Agent details
                agent_local = db.query(Agent).filter(Agent.id == purchase_records[0].agent_id).first()
                c.setFont("Helvetica", 10)
                c.drawString(20 * mm, height - 45 * mm, f"Agent: {agent_local.name if agent_local else ''}")
                c.drawString(20 * mm, height - 52 * mm, f"Contact: {agent_local.phone if agent_local else ''}")
                c.drawString(20 * mm, height - 59 * mm, f"Purchase Date: {purchase_records[0].purchase_date.strftime('%Y-%m-%d %H:%M:%S') if purchase_records[0].purchase_date else ''}")

                # Tyre breakdown table - include all records from this batch
                table_data = [["Tyre Type", "Count", "Weight(kg)", "Price/kg", "Cost"]]
                total_count = 0
                total_weight = 0
                total_cost = 0
                for p in p_list:
                    tyre_type_str = p.tyre_type.value if hasattr(p.tyre_type, 'value') else str(p.tyre_type)
                    table_data.append([
                        tyre_type_str,
                        str(p.tyre_count or ''),
                        str(p.weight or ''),
                        str(p.price_per_kg or ''),
                        str(p.total_value or '')
                    ])
                    total_count += (p.tyre_count or 0)
                    total_weight += (p.weight or 0)
                    total_cost += (p.total_value or 0)

                table = Table(table_data, colWidths=[40*mm,25*mm,30*mm,30*mm,35*mm])
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
                    ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
                    ('FONT', (0, 0), (-1, -1), 'Helvetica', 9),
                    ('ALIGN', (1, 0), (-1, -1), 'RIGHT')
                ]))

                table.wrapOn(c, width, height)
                table.drawOn(c, 20 * mm, height - 120 * mm)

                # Totals
                c.setFont("Helvetica-Bold", 10)
                c.drawString(20 * mm, height - 130 * mm - 30, f"Total Tyre Count: {total_count}")
                c.drawString(20 * mm, height - 140 * mm - 30, f"Total Weight: {total_weight} kg")
                c.drawString(20 * mm, height - 150 * mm - 30, f"Total Cost: ₹{total_cost}")

                # Receiving section
                recv_y = 60 * mm
                c.setFont("Helvetica", 10)
                c.drawString(20 * mm, recv_y + 30, "Receiver Name: ______________________")
                c.drawString(20 * mm, recv_y + 10, "Receiver Signature: __________________")
                c.drawString(20 * mm, recv_y - 10, "Date: _______________________________")

                c.setFont("Helvetica", 9)
                c.drawString(20 * mm, 20 * mm, "Generated by Tungstn Technologies")
                c.drawRightString(width - 20 * mm, 20 * mm, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")

                c.showPage()
                c.save()

                with open(path, 'wb') as f:
                    f.write(buffer.getvalue())

            _generate_batch(purchase_records)
            generated = [p.id for p in purchase_records]
        except Exception as e:
            print(f"Failed to generate batch invoice: {e}")
    except Exception:
        pass

    return {
        "message": "Purchase recorded successfully",
        "total_value": total_purchase_value,
        "purchase_count": len(purchase_records),
        "purchase_ids": [p.id for p in purchase_records],
        "invoices_generated": generated
    }

@app.get("/api/stock", response_model=List[StockResponse])
def get_stock(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Stock).all()

@app.post("/api/processing")
def process_tyres(
    weight: float,
    cutting_cost: float,
    extra_cost: float = 0.0,
    bike_count: int = 0,
    car_count: int = 0,
    others_count: int = 0,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Processing now only includes cutting cost per kg plus any allocated extra cost.
    total_cost = cutting_cost * weight + extra_cost
    
    raw_stock = db.query(Stock).filter(Stock.stage == StockStage.RAW).all()
    remaining_weight = weight
    
    for stock in raw_stock:
        if remaining_weight <= 0:
            break
        
        if stock.weight >= remaining_weight:
            stock.weight -= remaining_weight
            
            cut_stock = db.query(Stock).filter(
                Stock.tyre_type == stock.tyre_type,
                Stock.stage == StockStage.CUT
            ).first()
            
            if cut_stock:
                cut_stock.weight += remaining_weight
            else:
                cut_stock = Stock(
                    tyre_type=stock.tyre_type,
                    stage=StockStage.CUT,
                    weight=remaining_weight,
                    value=0
                )
                db.add(cut_stock)
            
            remaining_weight = 0
        else:
            remaining_weight -= stock.weight
            
            cut_stock = db.query(Stock).filter(
                Stock.tyre_type == stock.tyre_type,
                Stock.stage == StockStage.CUT
            ).first()
            
            if cut_stock:
                cut_stock.weight += stock.weight
            else:
                cut_stock = Stock(
                    tyre_type=stock.tyre_type,
                    stage=StockStage.CUT,
                    weight=stock.weight,
                    value=0
                )
                db.add(cut_stock)
            
            stock.weight = 0
    
    # store processing record - keep loading/transport fields as 0 since they're not part of processing
    processing = Processing(
        weight_processed=weight,
        cutting_cost_per_kg=cutting_cost,
        loading_cost_per_kg=0.0,
        transport_cost_per_kg=0.0,
        total_cost=total_cost
    )
    db.add(processing)
    
    financial = db.query(Financial).first()
    financial.total_expenses += total_cost
    financial.current_capital -= total_cost
    
    transaction = Transaction(
        transaction_type=TransactionType.OUTFLOW.value,
        category="Processing",
        amount=total_cost,
        description=f"Processing {weight}kg - Cutting only; extra cost allocated ₹{extra_cost}",
        balance_after=financial.current_capital
    )
    db.add(transaction)
    
    db.commit()
    return {"message": "Processing recorded successfully", "total_cost": total_cost}


@app.get("/api/stock-counts")
def get_stock_counts(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    # Approximate tyre counts from tyre_purchases table by summing tyre_count
    bike_count = db.query(TyrePurchase).filter(TyrePurchase.tyre_type == TyreType.BIKE).with_entities(func.coalesce(func.sum(TyrePurchase.tyre_count), 0)).scalar()
    car_count = db.query(TyrePurchase).filter(TyrePurchase.tyre_type == TyreType.CAR).with_entities(func.coalesce(func.sum(TyrePurchase.tyre_count), 0)).scalar()
    others_count = db.query(TyrePurchase).filter(TyrePurchase.tyre_type == TyreType.OTHERS).with_entities(func.coalesce(func.sum(TyrePurchase.tyre_count), 0)).scalar()
    total = (bike_count or 0) + (car_count or 0) + (others_count or 0)
    return {"bike": int(bike_count or 0), "car": int(car_count or 0), "others": int(others_count or 0), "total": int(total)}

@app.get("/api/available-stock")
def get_available_stock(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Get total weight of stock in CUT stage that has NOT been exported yet.
    
    This excludes:
    - RAW stage stock (not yet processed/cut)
    - EXPORTED stage stock (already exported or in progress for export)
    
    Only returns stock that is cut, ready, and available for new exports.
    """
    # Only CUT stage stock is available for export (tyres that are cut and ready)
    # Note: EXPORTED stage includes weight that's in progress or already exported
    available_weight = db.query(Stock).filter(Stock.stage == StockStage.CUT).with_entities(func.coalesce(func.sum(Stock.weight), 0)).scalar()
    
    print(f"DEBUG: Available CUT stock = {available_weight}")
    
    return {"available_weight": float(available_weight or 0)}

@app.post("/api/exports", response_model=ExportResponse)
def create_export(export: ExportCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        print(f"\n=== Creating Export ===")
        print(f"Export Date: {export.export_date}")
        print(f"Vehicle: {export.vehicle_number}")
        print(f"Weight: {export.weight}, Price/kg: {export.price_per_kg}")
        print(f"GST %: {export.gst_percentage}, Loading: {export.loading_cost}, Transport: {export.transport_cost}")
        
        taxable_amount = export.weight * export.price_per_kg
        gst_amount = (taxable_amount * export.gst_percentage) / 100
        total_invoice = taxable_amount + gst_amount
        total_export_cost = taxable_amount + export.loading_cost + export.transport_cost
        
        print(f"Calculated - Taxable: {taxable_amount}, GST: {gst_amount}, Invoice: {total_invoice}, Export Cost: {total_export_cost}")
        
        new_export = Export(
            export_date=export.export_date,
            vehicle_number=export.vehicle_number,
            weight=export.weight,
            price_per_kg=export.price_per_kg,
            taxable_amount=taxable_amount,
            gst_percentage=export.gst_percentage,
            gst_amount=gst_amount,
            total_invoice=total_invoice,
            loading_cost=export.loading_cost,
            transport_cost=export.transport_cost,
            total_export_cost=total_export_cost
        )
        db.add(new_export)
        # Flush to obtain primary key for downstream financial transaction reference
        db.flush()
        
        cut_stock = db.query(Stock).filter(Stock.stage == StockStage.CUT).all()
        remaining_weight = export.weight
        
        print(f"Found {len(cut_stock)} cut stock entries, processing {remaining_weight}kg...")
        
        for stock in cut_stock:
            if remaining_weight <= 0:
                break
            
            if stock.weight >= remaining_weight:
                stock.weight -= remaining_weight
                
                exported_stock = db.query(Stock).filter(
                    Stock.tyre_type == stock.tyre_type,
                    Stock.stage == StockStage.EXPORTED
                ).first()
                
                if exported_stock:
                    exported_stock.weight += remaining_weight
                else:
                    exported_stock = Stock(
                        tyre_type=stock.tyre_type,
                        stage=StockStage.EXPORTED,
                        weight=remaining_weight,
                        value=0
                    )
                    db.add(exported_stock)
                
                remaining_weight = 0
            else:
                remaining_weight -= stock.weight
                
                exported_stock = db.query(Stock).filter(
                    Stock.tyre_type == stock.tyre_type,
                    Stock.stage == StockStage.EXPORTED
                ).first()
                
                if exported_stock:
                    exported_stock.weight += stock.weight
                else:
                    exported_stock = Stock(
                        tyre_type=stock.tyre_type,
                        stage=StockStage.EXPORTED,
                        weight=stock.weight,
                        value=0
                    )
                    db.add(exported_stock)
                
                stock.weight = 0
        
        financial = db.query(Financial).first()
        if not financial:
            financial = Financial(total_investment=500000, current_capital=500000)
            db.add(financial)
            db.flush()
        
        # Update GST accrual
        financial.gst_pending += gst_amount
        print(f"Updated GST pending to: {financial.gst_pending}")

        # Capture export-related cash outflow (loading + transport)
        export_expense = (export.loading_cost or 0) + (export.transport_cost or 0)
        if export_expense:
            financial.total_expenses += export_expense
            financial.current_capital -= export_expense
            transaction = Transaction(
                transaction_type=TransactionType.OUTFLOW.value,
                category="Export Expense",
                amount=export_expense,
                description=f"Export #{new_export.id} - Loading/Transport",
                balance_after=financial.current_capital,
                reference_id=new_export.id,
                reference_type="export"
            )
            db.add(transaction)
        
        db.commit()
        db.refresh(new_export)
        print(f"Export created successfully with ID: {new_export.id}")
        return new_export
    
    except Exception as e:
        db.rollback()
        print(f"ERROR creating export: {str(e)}")
        raise HTTPException(status_code=400, detail=f"Failed to create export: {str(e)}")

@app.get("/api/exports", response_model=List[ExportResponse])
def get_exports(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Export).all()

@app.post("/api/exports/{export_id}/payment")
def record_payment(export_id: int, amount: float, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")
    
    export_record.seller_paid_amount = amount
    
    financial = db.query(Financial).first()
    financial.current_capital += amount
    financial.total_revenue += amount
    
    transaction = Transaction(
        transaction_type=TransactionType.INFLOW.value,
        category="Seller Payment",
        amount=amount,
        description=f"Export #{export_id} - Taxable Amount",
        balance_after=financial.current_capital,
        reference_id=export_id,
        reference_type="export"
    )
    db.add(transaction)
    
    db.commit()
    return {"message": "Payment recorded successfully"}

@app.put("/api/exports/{export_id}/status")
def update_export_status(export_id: int, status: str, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Generic status update endpoint (kept for compatibility; prefers new workflow endpoints)."""
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")
    
    # Validate status against ExportStatus values
    valid_statuses = [e.value for e in ExportStatus]
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail=f"Invalid status. Must be one of: {', '.join(valid_statuses)}")
    
    export_record.export_status = status
    db.commit()
    db.refresh(export_record)
    
    return {"message": f"Export status updated to {status}", "export": export_record}

@app.post("/api/gst/file")
def file_gst(filing: GSTFilingRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    export_record = db.query(Export).filter(Export.id == filing.export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")
    
    export_record.gst_status = GSTStatus.FILED
    export_record.gst_filing_date = filing.filing_date
    export_record.gst_receipt_number = filing.receipt_number
    
    db.commit()
    return {"message": "GST filed successfully"}

@app.post("/api/gst/collect")
def collect_gst(collection: GSTCollectionRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    export_record = db.query(Export).filter(Export.id == collection.export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")
    
    export_record.gst_status = GSTStatus.RECEIVED
    export_record.gst_collection_date = collection.collection_date
    
    financial = db.query(Financial).first()
    financial.current_capital += export_record.gst_amount
    financial.gst_pending -= export_record.gst_amount
    
    transaction = Transaction(
        transaction_type=TransactionType.INFLOW.value,
        category="GST Received",
        amount=export_record.gst_amount,
        description=f"GST for Export #{export_record.id}",
        balance_after=financial.current_capital,
        reference_id=export_record.id,
        reference_type="export_gst"
    )
    db.add(transaction)
    
    db.commit()
    return {"message": "GST collection recorded successfully"}

@app.post("/api/exports/{export_id}/workflow/stock-received", response_model=ExportResponse)
def mark_stock_received_and_validated(
    export_id: int,
    workflow: ExportWorkflowUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    First workflow step after export creation.

    - Allowed only when current status is EXPORT_INITIATED.
    - Captures the actual amount and an optional comment.
    - Automatically moves status to PAYMENT_PENDING_EXCLUDING_GST.
    """
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")

    if export_record.export_status != ExportStatus.EXPORT_INITIATED.value:
        raise HTTPException(
            status_code=400,
            detail="Stock can only be marked received/validated when export is in EXPORT_INITIATED status",
        )

    export_record.actual_amount = workflow.actual_amount
    export_record.status_comment = workflow.comment
    export_record.export_status = ExportStatus.PAYMENT_PENDING_EXCLUDING_GST.value

    db.commit()
    db.refresh(export_record)
    return export_record

@app.post("/api/exports/{export_id}/workflow/payment-received", response_model=ExportResponse)
def mark_payment_received_excluding_gst(
    export_id: int,
    request: PaymentReceivedRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Mark payment received (excluding GST).
    
    - Allowed only when status is PAYMENT_PENDING_EXCLUDING_GST.
    - Updates financials as income (using actual_amount).
    - Moves status to GST_FILING_PENDING.
    """
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")

    if export_record.export_status != ExportStatus.PAYMENT_PENDING_EXCLUDING_GST.value:
        raise HTTPException(
            status_code=400,
            detail="Payment can only be marked received when export is in PAYMENT_PENDING_EXCLUDING_GST status",
        )

    # Use actual_amount if set, otherwise use taxable_amount
    payment_amount = export_record.actual_amount or export_record.taxable_amount
    export_record.seller_paid_amount = payment_amount
    
    if request.comment:
        export_record.status_comment = request.comment
    
    # Update financials
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.flush()
    
    financial.current_capital += payment_amount
    financial.total_revenue += payment_amount
    
    # Create transaction
    transaction = Transaction(
        transaction_type=TransactionType.INFLOW.value,
        category="Export Payment (Excl. GST)",
        amount=payment_amount,
        description=f"Export #{export_id} - Payment received (excluding GST)",
        balance_after=financial.current_capital,
        reference_id=export_id,
        reference_type="export"
    )
    db.add(transaction)
    
    export_record.export_status = ExportStatus.GST_FILING_PENDING.value
    
    db.commit()
    db.refresh(export_record)
    return export_record

@app.post("/api/exports/{export_id}/workflow/gst-submitted", response_model=ExportResponse)
def mark_gst_submitted(
    export_id: int,
    request: GSTFilingSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Mark GST as submitted.
    
    - Allowed only when status is GST_FILING_PENDING.
    - Captures GST receipt number.
    - Moves status to AWAITING_SELLER_SETTLEMENT.
    """
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")

    if export_record.export_status != ExportStatus.GST_FILING_PENDING.value:
        raise HTTPException(
            status_code=400,
            detail="GST can only be submitted when export is in GST_FILING_PENDING status",
        )

    export_record.gst_receipt_number = request.gst_receipt_number
    export_record.gst_filing_date = datetime.utcnow()
    export_record.gst_status = GSTStatus.FILED
    
    if request.comment:
        export_record.status_comment = request.comment
    
    export_record.export_status = ExportStatus.AWAITING_SELLER_SETTLEMENT.value
    
    db.commit()
    db.refresh(export_record)
    return export_record

@app.post("/api/exports/{export_id}/workflow/gst-payment-received", response_model=ExportResponse)
def mark_gst_payment_received(
    export_id: int,
    request: GSTPaymentReceivedRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Mark GST payment received.
    
    - Allowed only when status is AWAITING_SELLER_SETTLEMENT.
    - Updates financials (income) and reduces pending GST.
    - Moves status to EXPORT_COMPLETED.
    """
    export_record = db.query(Export).filter(Export.id == export_id).first()
    if not export_record:
        raise HTTPException(status_code=404, detail="Export not found")

    if export_record.export_status != ExportStatus.AWAITING_SELLER_SETTLEMENT.value:
        raise HTTPException(
            status_code=400,
            detail="GST payment can only be marked received when export is in AWAITING_SELLER_SETTLEMENT status",
        )

    # Use provided amount or export's gst_amount
    gst_amount = request.gst_amount or export_record.gst_amount
    
    export_record.gst_collection_date = datetime.utcnow()
    export_record.gst_status = GSTStatus.RECEIVED
    
    if request.comment:
        export_record.status_comment = request.comment
    
    # Update financials
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.flush()
    
    financial.current_capital += gst_amount
    financial.total_revenue += gst_amount
    financial.gst_pending -= gst_amount
    
    # Create transaction
    transaction = Transaction(
        transaction_type=TransactionType.INFLOW.value,
        category="GST Payment Received",
        amount=gst_amount,
        description=f"Export #{export_id} - GST payment received",
        balance_after=financial.current_capital,
        reference_id=export_id,
        reference_type="export_gst"
    )
    db.add(transaction)
    
    export_record.export_status = ExportStatus.EXPORT_COMPLETED.value
    
    db.commit()
    db.refresh(export_record)
    return export_record

@app.get("/api/financials", response_model=FinancialResponse)
def get_financials(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    financial = db.query(Financial).first()
    if not financial:
        raise HTTPException(status_code=404, detail="Financial record not found")

    # compute agent aggregates
    agents = db.query(Agent).all()
    agent_allocated_total = sum((a.allocated_funds or 0) for a in agents)
    agent_balance_total = sum((a.balance or 0) for a in agents)
    agent_outstanding_total = sum((a.outstanding or 0) for a in agents)

    # compute net profit
    financial.net_profit = (financial.total_revenue or 0) - (financial.total_expenses or 0)
    db.commit()
    db.refresh(financial)

    # return assembled response including agent aggregates
    return {
        "total_investment": financial.total_investment,
        "current_capital": financial.current_capital,
        "total_revenue": financial.total_revenue,
        "total_expenses": financial.total_expenses,
        "agent_purchase_amount": financial.agent_purchase_amount,
        "agent_allocated_total": agent_allocated_total,
        "agent_balance_total": agent_balance_total,
        "agent_outstanding_total": agent_outstanding_total,
        "net_profit": financial.net_profit,
        "gst_pending": financial.gst_pending,
    }

@app.get("/api/transactions", response_model=List[TransactionResponse])
def get_transactions(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.query(Transaction).order_by(Transaction.transaction_date.desc()).all()


@app.post("/api/transactions", response_model=TransactionResponse)
def create_transaction(payload: TransactionCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """
    Create a manual transaction. If `transaction_date` is not provided, server will use current time.

    Business rules:
    - Inflow + category 'Investment' -> add to `total_investment` and to `current_capital`.
    - Inflow (other categories) -> add to `total_revenue` and `current_capital`.
    - Outflow -> add to `total_expenses` and subtract from `current_capital`.
    """
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.flush()

    txn_date = payload.transaction_date or datetime.utcnow()
    amount = float(payload.amount)

    # Normalize category for decision-making
    category_norm = (payload.category or '').strip().lower()

    if payload.transaction_type == TransactionType.INFLOW:
        # Investment is treated specially
        if category_norm == 'investment':
            financial.total_investment = float((financial.total_investment or 0) + amount)
            financial.current_capital = float((financial.current_capital or 0) + amount)
        else:
            financial.total_revenue = float((financial.total_revenue or 0) + amount)
            financial.current_capital = float((financial.current_capital or 0) + amount)
        tx_type_val = TransactionType.INFLOW.value
    else:
        # Outflow
        financial.total_expenses = float((financial.total_expenses or 0) + amount)
        financial.current_capital = float((financial.current_capital or 0) - amount)
        tx_type_val = TransactionType.OUTFLOW.value

    transaction = Transaction(
        transaction_date=txn_date,
        transaction_type=tx_type_val,
        category=payload.category,
        amount=amount,
        description=payload.description or '',
        balance_after=financial.current_capital
    )

    db.add(transaction)
    db.commit()
    db.refresh(transaction)
    return transaction

@app.get("/api/dashboard/stats")
def get_dashboard_stats(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    financial = db.query(Financial).first()
    if not financial:
        financial = Financial(total_investment=500000, current_capital=500000)
        db.add(financial)
        db.commit()
    
    agents_count = db.query(Agent).count()
    
    raw_stock = db.query(Stock).filter(Stock.stage == StockStage.RAW).all()
    cut_stock = db.query(Stock).filter(Stock.stage == StockStage.CUT).all()
    
    total_raw = sum(s.weight for s in raw_stock)
    total_cut = sum(s.weight for s in cut_stock)
    
    return {
        "current_capital": financial.current_capital,
        "total_stock_kg": total_raw + total_cut,
        "net_profit": financial.net_profit,
        "active_agents": agents_count,
        "gst_pending": financial.gst_pending
    }


# --------------------- PDF INVOICE ENDPOINTS ---------------------
PDF_DIR = os.path.join(os.path.dirname(__file__), 'invoices')
os.makedirs(PDF_DIR, exist_ok=True)


def _export_invoice_path(export_id: int) -> str:
    return os.path.join(PDF_DIR, f"export_{export_id}.pdf")


@app.post("/api/exports/{export_id}/invoice")
def generate_export_invoice(export_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    export = db.query(Export).filter(Export.id == export_id).first()
    if not export:
        raise HTTPException(status_code=404, detail="Export not found")

    path = _export_invoice_path(export_id)
    try:
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        # Header
        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(width / 2, height - 30 * mm, "SRINIVASA VALGANAISING WORKS & TYRES")

        c.setFont("Helvetica", 10)
        c.drawString(20 * mm, height - 40 * mm, f"Export ID: #{export.id}")
        c.drawString(20 * mm, height - 47 * mm, f"Invoice Date: {export.export_date.strftime('%Y-%m-%d %H:%M:%S') if export.export_date else ''}")
        c.drawString(20 * mm, height - 54 * mm, f"Vehicle Number: {export.vehicle_number}")

        # Table header and rows
        table_data = [["Description", "Value"]]
        table_data.append(["Weight (kg)", f"{export.weight}"])
        table_data.append(["Price per kg", f"{export.price_per_kg}"])
        table_data.append(["Taxable Amount", f"{export.taxable_amount}"])
        table_data.append(["GST (5%)", f"{export.gst_amount}"])
        table_data.append(["Total Invoice Amount", f"{export.total_invoice}"])

        table = Table(table_data, colWidths=[100 * mm, 60 * mm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONT', (0, 0), (-1, -1), 'Helvetica', 9),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT')
        ]))

        w, h = table.wrapOn(c, width, height)
        table.drawOn(c, 20 * mm, height - 110 * mm)

        # Footer
        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, 20 * mm, "Generated by Tungstn Technologies")
        c.drawRightString(width - 20 * mm, 20 * mm, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")
        c.showPage()
        c.save()

        with open(path, 'wb') as f:
            f.write(buffer.getvalue())

        return {"message": "Invoice generated", "path": path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")


@app.get("/api/exports/{export_id}/invoice")
def get_export_invoice(export_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    path = _export_invoice_path(export_id)
    if not os.path.exists(path):
        # Try to generate on-the-fly
        generate_export_invoice(export_id, db, current_user)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Invoice not found")
    return FileResponse(path, media_type='application/pdf', filename=f"export_{export_id}.pdf")


# Purchase invoice endpoints (Tyre Purchase)
def _purchase_invoice_path(purchase_id: int) -> str:
    return os.path.join(PDF_DIR, f"purchase_{purchase_id}.pdf")


@app.post("/api/purchases/{purchase_id}/invoice")
def generate_purchase_invoice(purchase_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    purchase = db.query(TyrePurchase).filter(TyrePurchase.id == purchase_id).first()
    if not purchase:
        raise HTTPException(status_code=404, detail="Purchase not found")

    agent = db.query(Agent).filter(Agent.id == purchase.agent_id).first()
    
    path = _purchase_invoice_path(purchase_id)
    try:
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        c.setFont("Helvetica-Bold", 14)
        c.drawCentredString(width / 2, height - 30 * mm, "SRINIVASA VALGANAISING WORKS & TYRES")

        # Agent details
        c.setFont("Helvetica", 10)
        c.drawString(20 * mm, height - 45 * mm, f"Agent: {agent.name if agent else ''}")
        c.drawString(20 * mm, height - 52 * mm, f"Contact: {agent.phone if agent else ''}")
        c.drawString(20 * mm, height - 59 * mm, f"Purchase Date: {purchase.purchase_date.strftime('%Y-%m-%d %H:%M:%S') if purchase.purchase_date else ''}")

        # Tyre breakdown table - shows this specific purchase
        table_data = [["Tyre Type", "Count", "Weight(kg)", "Price/kg", "Cost"]]
        total_count = purchase.tyre_count or 0
        total_weight = purchase.weight or 0
        total_cost = purchase.total_value or 0
        
        tyre_type_str = purchase.tyre_type.value if hasattr(purchase.tyre_type, 'value') else str(purchase.tyre_type)
        table_data.append([
            tyre_type_str,
            str(purchase.tyre_count or ''),
            str(purchase.weight or ''),
            str(purchase.price_per_kg or ''),
            str(purchase.total_value or '')
        ])

        table = Table(table_data, colWidths=[40*mm,25*mm,30*mm,30*mm,35*mm])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.lightgrey),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
            ('FONT', (0, 0), (-1, -1), 'Helvetica', 9),
            ('ALIGN', (1, 0), (-1, -1), 'RIGHT')
        ]))

        table.wrapOn(c, width, height)
        table.drawOn(c, 20 * mm, height - 120 * mm)

        # Totals
        c.setFont("Helvetica-Bold", 10)
        c.drawString(20 * mm, height - 130 * mm - 30, f"Total Tyre Count: {total_count}")
        c.drawString(20 * mm, height - 140 * mm - 30, f"Total Weight: {total_weight} kg")
        c.drawString(20 * mm, height - 150 * mm - 30, f"Total Cost: ₹{total_cost}")

        # Receiving section
        recv_y = 60 * mm
        c.setFont("Helvetica", 10)
        c.drawString(20 * mm, recv_y + 30, "Receiver Name: ______________________")
        c.drawString(20 * mm, recv_y + 10, "Receiver Signature: __________________")
        c.drawString(20 * mm, recv_y - 10, "Date: _______________________________")

        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, 20 * mm, "Generated by Tungstn Technologies")
        c.drawRightString(width - 20 * mm, 20 * mm, f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')}")

        c.showPage()
        c.save()

        with open(path, 'wb') as f:
            f.write(buffer.getvalue())

        return {"message": "Purchase invoice generated", "path": path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")


@app.get("/api/purchases/{purchase_id}/invoice")
def get_purchase_invoice(purchase_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    path = _purchase_invoice_path(purchase_id)
    if not os.path.exists(path):
        generate_purchase_invoice(purchase_id, db, current_user)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Purchase invoice not found")
    return FileResponse(path, media_type='application/pdf', filename=f"purchase_{purchase_id}.pdf")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)