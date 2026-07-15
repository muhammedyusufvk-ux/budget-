import streamlit as st
import pandas as pd
import plotly.express as px
import sqlite3
from datetime import datetime

# Database Configuration
DB_NAME = "finance.db"

# Check if we are using PostgreSQL (Cloud) or SQLite (Local)
try:
    IS_POSTGRES = "postgres" in st.secrets
except Exception:
    IS_POSTGRES = False

# SQL Placeholder parameter style formatting
P = "%s" if IS_POSTGRES else "?"

# Strictly enforced category list
CATEGORIES = [
    'Food morning', 'Food noon', 'Food evening', 'Food night',
    'Travel', 'College expense', 'Room Rent', 'Debt',
    'Other expense', 'Stationary', 'Petrol'
]

def get_connection():
    """Returns the appropriate database connection (PostgreSQL or SQLite)."""
    if IS_POSTGRES:
        import psycopg2
        pg = st.secrets["postgres"]
        return psycopg2.connect(
            host=pg["host"],
            database=pg["database"],
            user=pg["user"],
            password=pg["password"],
            port=pg.get("port", 5432),
            sslmode="require",
            connect_timeout=10
        )
    else:
        return sqlite3.connect(DB_NAME, timeout=10)

def init_db():
    """Initializes the database schema for either PostgreSQL or SQLite."""
    conn = get_connection()
    cursor = conn.cursor()
    
    if IS_POSTGRES:
        # Create wallet table for Postgres
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS wallet (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            balance DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (balance >= 0.0)
        )
        """)
        # Create expenses table for Postgres
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id SERIAL PRIMARY KEY,
            amount DOUBLE PRECISION NOT NULL CHECK (amount > 0.0),
            category VARCHAR(50) NOT NULL CHECK (category IN (
                'Food morning', 'Food noon', 'Food evening', 'Food night',
                'Travel', 'College expense', 'Room Rent', 'Debt',
                'Other expense', 'Stationary', 'Petrol'
            )),
            date VARCHAR(20) NOT NULL,
            notes TEXT
        )
        """)
        # Create deposits table for Postgres
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            id SERIAL PRIMARY KEY,
            amount DOUBLE PRECISION NOT NULL CHECK (amount > 0.0),
            date VARCHAR(20) NOT NULL,
            notes TEXT
        )
        """)
    else:
        # Create wallet table for SQLite
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS wallet (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            balance REAL NOT NULL DEFAULT 0.0 CHECK (balance >= 0.0)
        )
        """)
        # Create expenses table for SQLite
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL NOT NULL CHECK (amount > 0.0),
            category TEXT NOT NULL CHECK (category IN (
                'Food morning', 'Food noon', 'Food evening', 'Food night',
                'Travel', 'College expense', 'Room Rent', 'Debt',
                'Other expense', 'Stationary', 'Petrol'
            )),
            date TEXT NOT NULL,
            notes TEXT
        )
        """)
        # Create deposits table for SQLite
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS deposits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL NOT NULL CHECK (amount > 0.0),
            date TEXT NOT NULL,
            notes TEXT
        )
        """)
    
    # Seed the wallet record if not present
    cursor.execute("SELECT COUNT(*) FROM wallet")
    wallet_count = cursor.fetchone()[0]
    if wallet_count == 0:
        cursor.execute("INSERT INTO wallet (id, balance) VALUES (1, 0.0)")
    
    # Seed deposits with existing wallet balance if deposits is empty and balance is positive
    cursor.execute("SELECT COUNT(*) FROM deposits")
    dep_count = cursor.fetchone()[0]
    cursor.execute("SELECT balance FROM wallet WHERE id = 1")
    wallet_bal = cursor.fetchone()[0]
    if dep_count == 0 and wallet_bal > 0:
        cursor.execute(f"""
        INSERT INTO deposits (amount, date, notes) 
        VALUES ({P}, {P}, 'Initial Wallet Balance')
        """, (wallet_bal, datetime.today().strftime('%Y-%m-%d')))
        
    conn.commit()
    conn.close()

def get_balance():
    """Fetches the current wallet balance."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT balance FROM wallet WHERE id = 1")
    row = cursor.fetchone()
    conn.close()
    return row[0] if row else 0.0

def deposit_money(amount, date_str=None, notes="Sidebar deposit"):
    """Deposits a positive amount, logging the record and updating the wallet balance."""
    if amount <= 0:
        raise ValueError("Deposit amount must be positive.")
    if not date_str:
        date_str = datetime.today().strftime('%Y-%m-%d')
        
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Increase wallet balance
        cursor.execute(f"UPDATE wallet SET balance = balance + {P} WHERE id = 1", (amount,))
        # Log the deposit record
        cursor.execute(f"""
        INSERT INTO deposits (amount, date, notes)
        VALUES ({P}, {P}, {P})
        """, (amount, date_str, notes))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def add_expense(amount, category, date_str, notes):
    """Deducts expense amount from wallet and logs the transaction."""
    if amount <= 0:
        raise ValueError("Expense amount must be positive.")
    if category not in CATEGORIES:
        raise ValueError(f"Category '{category}' is invalid.")
        
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Check current balance
        cursor.execute("SELECT balance FROM wallet WHERE id = 1")
        balance = cursor.fetchone()[0]
        if balance < amount:
            raise ValueError(f"Insufficient funds! Wallet balance is ₹{balance:.2f}, but expense is ₹{amount:.2f}.")
        
        # Deduct wallet
        cursor.execute(f"UPDATE wallet SET balance = balance - {P} WHERE id = 1", (amount,))
        
        # Insert expense
        cursor.execute(f"""
        INSERT INTO expenses (amount, category, date, notes)
        VALUES ({P}, {P}, {P}, {P})
        """, (amount, category, date_str, notes))
        
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def get_expenses_df():
    """Loads all expense records as a Pandas DataFrame."""
    conn = get_connection()
    df = pd.read_sql_query("SELECT id, amount, category, date, notes FROM expenses ORDER BY date DESC, id DESC", conn)
    conn.close()
    return df

def get_deposits_df():
    """Loads all deposit records as a Pandas DataFrame."""
    conn = get_connection()
    df = pd.read_sql_query("SELECT id, amount, date, notes FROM deposits ORDER BY date DESC, id DESC", conn)
    conn.close()
    return df

def apply_grid_updates(original_df, changes):
    """Applies bulk grid cell changes/deletes from st.data_editor transactionally for expenses."""
    edited = changes.get("edited_rows", {})
    deleted = changes.get("deleted_rows", [])
    added = changes.get("added_rows", [])
    
    if not edited and not deleted and not added:
        return True, "No changes detected."
        
    conn = get_connection()
    cursor = conn.cursor()
    
    # Start manual transaction block for Postgres compatibility
    if IS_POSTGRES:
        conn.autocommit = False
    else:
        conn.execute("BEGIN TRANSACTION")
    
    try:
        # Fetch current wallet balance
        cursor.execute("SELECT balance FROM wallet WHERE id = 1")
        current_balance = cursor.fetchone()[0]
        
        net_change = 0.0
        ops = []
        
        # 1. Process deletes (refund the wallet)
        for idx in deleted:
            row = original_df.iloc[idx]
            expense_id = int(row['id'])
            amount = float(row['amount'])
            
            net_change -= amount
            ops.append(("delete", expense_id, amount, None))
            
        # 2. Process edits (deduct/refund differences)
        for idx_str, updates in edited.items():
            idx = int(idx_str)
            if idx in deleted:
                continue  # Skip updates if row is deleted
                
            row = original_df.iloc[idx]
            expense_id = int(row['id'])
            old_amount = float(row['amount'])
            
            new_amount_val = updates.get("amount")
            new_amount = float(new_amount_val) if new_amount_val is not None else old_amount
            new_category = updates.get("category", row["category"])
            
            # Format and validate dates
            new_date = updates.get("date", row["date"])
            if hasattr(new_date, "strftime"):
                new_date = new_date.strftime('%Y-%m-%d')
            else:
                new_date = str(new_date)
                
            new_notes = updates.get("notes", row["notes"])
            
            if new_category not in CATEGORIES:
                raise ValueError(f"Invalid category: {new_category}")
            if new_amount <= 0:
                raise ValueError("Amount must be greater than zero.")
                
            net_change += (new_amount - old_amount)
            ops.append(("update", expense_id, new_amount, (new_category, new_date, new_notes)))
            
        # 3. Process additions
        for new_row in added:
            amount_val = new_row.get("amount")
            amount = float(amount_val) if amount_val is not None else 0.0
            category = new_row.get("category", "Other expense")
            if category is None:
                category = "Other expense"
            
            date_val = new_row.get("date", datetime.today().strftime('%Y-%m-%d'))
            if hasattr(date_val, "strftime"):
                date_val = date_val.strftime('%Y-%m-%d')
            else:
                date_val = str(date_val)
                
            notes = new_row.get("notes", "")
            if notes is None:
                notes = ""
                
            if category not in CATEGORIES:
                raise ValueError(f"Invalid category: {category}")
            if amount <= 0:
                raise ValueError("Amount must be greater than zero.")
                
            net_change += amount
            ops.append(("insert", None, amount, (category, date_val, notes)))
            
        # Balance overdraft validation
        if current_balance - net_change < 0:
            raise ValueError(f"Insufficient funds! Net balance deduction of ₹{net_change:.2f} exceeds available wallet balance of ₹{current_balance:.2f}.")
            
        # Apply commands
        for op_type, exp_id, amt, details in ops:
            if op_type == "delete":
                cursor.execute(f"DELETE FROM expenses WHERE id = {P}", (exp_id,))
            elif op_type == "update":
                category, date_str, notes = details
                cursor.execute(f"""
                UPDATE expenses 
                SET amount = {P}, category = {P}, date = {P}, notes = {P}
                WHERE id = {P}
                """, (amt, category, date_str, notes, exp_id))
            elif op_type == "insert":
                category, date_str, notes = details
                cursor.execute(f"""
                INSERT INTO expenses (amount, category, date, notes)
                VALUES ({P}, {P}, {P}, {P})
                """, (amt, category, date_str, notes))
                
        # Adjust wallet balance
        cursor.execute(f"UPDATE wallet SET balance = balance - {P} WHERE id = 1", (net_change,))
        
        conn.commit()
        return True, "Successfully updated database."
    except Exception as e:
        conn.rollback()
        return False, str(e)
    finally:
        conn.close()

def apply_deposit_grid_updates(original_df, changes):
    """Applies bulk grid cell changes/deletes from st.data_editor transactionally for deposits."""
    edited = changes.get("edited_rows", {})
    deleted = changes.get("deleted_rows", [])
    added = changes.get("added_rows", [])
    
    if not edited and not deleted and not added:
        return True, "No changes detected."
        
    conn = get_connection()
    cursor = conn.cursor()
    
    # Start manual transaction block for Postgres compatibility
    if IS_POSTGRES:
        conn.autocommit = False
    else:
        conn.execute("BEGIN TRANSACTION")
    
    try:
        # Fetch current wallet balance
        cursor.execute("SELECT balance FROM wallet WHERE id = 1")
        current_balance = cursor.fetchone()[0]
        
        net_change = 0.0
        ops = []
        
        # 1. Process deletes (subtracting from wallet balance)
        for idx in deleted:
            row = original_df.iloc[idx]
            deposit_id = int(row['id'])
            amount = float(row['amount'])
            
            net_change -= amount
            ops.append(("delete", deposit_id, amount, None))
            
        # 2. Process edits (adding or subtracting difference)
        for idx_str, updates in edited.items():
            idx = int(idx_str)
            if idx in deleted:
                continue  # Skip updates if row is deleted
                
            row = original_df.iloc[idx]
            deposit_id = int(row['id'])
            old_amount = float(row['amount'])
            
            new_amount_val = updates.get("amount")
            new_amount = float(new_amount_val) if new_amount_val is not None else old_amount
            
            new_date = updates.get("date", row["date"])
            if hasattr(new_date, "strftime"):
                new_date = new_date.strftime('%Y-%m-%d')
            else:
                new_date = str(new_date)
                
            new_notes = updates.get("notes", row["notes"])
            
            if new_amount <= 0:
                raise ValueError("Deposit amount must be greater than zero.")
                
            net_change += (new_amount - old_amount)
            ops.append(("update", deposit_id, new_amount, (new_date, new_notes)))
            
        # 3. Process additions
        for new_row in added:
            amount_val = new_row.get("amount")
            amount = float(amount_val) if amount_val is not None else 0.0
            
            date_val = new_row.get("date", datetime.today().strftime('%Y-%m-%d'))
            if hasattr(date_val, "strftime"):
                date_val = date_val.strftime('%Y-%m-%d')
            else:
                date_val = str(date_val)
                
            notes = new_row.get("notes", "Grid deposit")
            if notes is None:
                notes = "Grid deposit"
                
            if amount <= 0:
                raise ValueError("Deposit amount must be greater than zero.")
                
            net_change += amount
            ops.append(("insert", None, amount, (date_val, notes)))
            
        # Balance overdraft validation
        if current_balance + net_change < 0:
            raise ValueError(f"Cannot apply changes! Deleting/reducing these deposits would deduct ₹{abs(net_change):.2f} from the wallet, causing an overdraft (current balance is ₹{current_balance:.2f}).")
            
        # Apply commands
        for op_type, dep_id, amt, details in ops:
            if op_type == "delete":
                cursor.execute(f"DELETE FROM deposits WHERE id = {P}", (dep_id,))
            elif op_type == "update":
                date_str, notes = details
                cursor.execute(f"""
                UPDATE deposits 
                SET amount = {P}, date = {P}, notes = {P}
                WHERE id = {P}
                """, (amt, date_str, notes, dep_id))
            elif op_type == "insert":
                date_str, notes = details
                cursor.execute(f"""
                INSERT INTO deposits (amount, date, notes)
                VALUES ({P}, {P}, {P})
                """, (amt, date_str, notes))
                
        # Adjust wallet balance
        cursor.execute(f"UPDATE wallet SET balance = balance + {P} WHERE id = 1", (net_change,))
        
        conn.commit()
        return True, "Successfully updated deposits."
    except Exception as e:
        conn.rollback()
        return False, str(e)
    finally:
        conn.close()

def clear_all_data():
    """Deletes all expense, deposit logs and resets wallet balance to 0.0."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM expenses")
        cursor.execute("DELETE FROM deposits")
        cursor.execute(f"UPDATE wallet SET balance = 0.0 WHERE id = 1")
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

def monthly_reset():
    """Deletes all transactions history but carries forward current wallet balance."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        # Get current balance to carry forward
        cursor.execute("SELECT balance FROM wallet WHERE id = 1")
        current_bal = cursor.fetchone()[0]
        
        # Delete histories
        cursor.execute("DELETE FROM expenses")
        cursor.execute("DELETE FROM deposits")
        
        # Log carried forward balance as a fresh deposit record (if positive)
        if current_bal > 0:
            cursor.execute(f"""
            INSERT INTO deposits (amount, date, notes)
            VALUES ({P}, {P}, 'Balance Carried Forward (Monthly Reset)')
            """, (current_bal, datetime.today().strftime('%Y-%m-%d')))
            
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

# Page Setup and Styling
st.set_page_config(
    page_title="WalletWise | Personal Finance Dashboard",
    page_icon="💰",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Initialize database schema
init_db()

# Custom styles injection for high-end aesthetics
st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@300;400;500;600;700;800&display=swap');
    
    * {
        font-family: 'Plus Jakarta Sans', sans-serif;
    }
    
    .stApp {
        background-color: #0A0D16;
        color: #E5E7EB;
    }
    
    /* Sidebar customization */
    section[data-testid="stSidebar"] {
        background-color: #0F1220;
        border-right: 1px solid #1E293B;
        padding-top: 1rem;
    }
    
    /* Balance display card styling */
    .balance-card {
        background: linear-gradient(135deg, #10B981 0%, #059669 100%);
        border-radius: 16px;
        padding: 1.5rem;
        color: white;
        margin-bottom: 1.5rem;
        box-shadow: 0 8px 32px 0 rgba(16, 185, 129, 0.2);
        border: 1px solid rgba(255, 255, 255, 0.1);
    }
    .balance-card h3 {
        margin: 0;
        font-size: 0.85rem;
        text-transform: uppercase;
        letter-spacing: 1.5px;
        opacity: 0.9;
        font-weight: 600;
    }
    .balance-card h1 {
        margin: 8px 0 0 0;
        font-size: 2.3rem;
        font-weight: 800;
    }
    
    /* Grid metric card styling */
    .metric-card {
        background: #111422;
        border: 1px solid #1E293B;
        border-radius: 16px;
        padding: 1.25rem;
        box-shadow: 0 4px 20px rgba(0, 0, 0, 0.15);
        margin-bottom: 1rem;
    }
    
    /* Custom button behavior */
    div.stButton > button:first-child {
        background: linear-gradient(90deg, #3B82F6 0%, #2563EB 100%);
        color: white;
        border: None;
        border-radius: 8px;
        font-weight: 600;
        transition: all 0.25s ease;
        box-shadow: 0 4px 12px 0 rgba(37, 99, 235, 0.2);
        width: 100%;
        padding: 0.5rem 1rem;
    }
    div.stButton > button:first-child:hover {
        transform: translateY(-2px);
        box-shadow: 0 6px 16px 0 rgba(37, 99, 235, 0.35);
        background: linear-gradient(90deg, #2563EB 0%, #1D4ED8 100%);
    }
    
    /* Success button variant (deposit) */
    div[data-testid="stSidebar"] div.stButton > button:first-child {
        background: linear-gradient(90deg, #10B981 0%, #059669 100%);
        box-shadow: 0 4px 12px 0 rgba(16, 185, 129, 0.2);
    }
    div[data-testid="stSidebar"] div.stButton > button:first-child:hover {
        background: linear-gradient(90deg, #059669 0%, #047857 100%);
        box-shadow: 0 6px 16px 0 rgba(16, 185, 129, 0.35);
    }
    
    /* Danger popover buttons styling overrides */
    button[key*="danger"] {
        background: #DC2626 !important;
    }
</style>
""", unsafe_allow_html=True)

# Main Application Title
st.markdown("<h1 style='color: #F3F4F6; margin-bottom: 2rem; font-weight:800; letter-spacing:-1px;'>WalletWise Ledger 💰</h1>", unsafe_allow_html=True)

# SIDEBAR: WALLET MANAGER & ADD EXPENSE FORM
st.sidebar.markdown("<h2 style='margin-bottom:0.5rem;'>Wallet Balance</h2>", unsafe_allow_html=True)
current_wallet_balance = get_balance()

st.sidebar.markdown(f"""
<div class="balance-card">
    <h3>Wallet Balance</h3>
    <h1>₹{current_wallet_balance:,.2f}</h1>
</div>
""", unsafe_allow_html=True)

# Deposit Section
st.sidebar.subheader("Deposit Funds")
dep_amount = st.sidebar.number_input("Deposit Amount (₹)", min_value=0.0, step=10.0, format="%.2f", key="deposit_input")
dep_notes = st.sidebar.text_input("Deposit Note (Optional)", "Sidebar deposit", key="dep_notes_input")
if st.sidebar.button("Deposit Funds", key="deposit_btn"):
    if dep_amount > 0:
        deposit_money(dep_amount, notes=dep_notes)
        st.sidebar.success(f"Deposited ₹{dep_amount:.2f} successfully!")
        st.rerun()
    else:
        st.sidebar.error("Amount must be positive.")

st.sidebar.markdown("<hr style='border-color:#1E293B;'/>", unsafe_allow_html=True)

# Add Expense Section
st.sidebar.subheader("Log Expense")
exp_amount = st.sidebar.number_input("Expense Amount (₹)", min_value=0.0, step=5.0, format="%.2f", key="expense_input")
exp_category = st.sidebar.selectbox("Category", CATEGORIES, index=0)
exp_date = st.sidebar.date_input("Date", datetime.today())
exp_notes = st.sidebar.text_input("Notes / Description", "")

if st.sidebar.button("Add Expense Record", key="expense_btn"):
    if exp_amount <= 0:
        st.sidebar.error("Expense amount must be positive.")
    elif exp_amount > current_wallet_balance:
        st.sidebar.error("Insufficient funds in wallet!")
    else:
        try:
            add_expense(exp_amount, exp_category, exp_date.strftime('%Y-%m-%d'), exp_notes)
            st.sidebar.success(f"Logged ₹{exp_amount:.2f} to {exp_category}!")
            st.rerun()
        except Exception as e:
            st.sidebar.error(f"Error: {str(e)}")

st.sidebar.markdown("<hr style='border-color:#1E293B;'/>", unsafe_allow_html=True)

# Sidebar System Reset Actions (Danger Zone)
st.sidebar.subheader("Database Maintenance")
with st.sidebar.popover("⚠️ Reset Ledger Actions", use_container_width=True):
    st.markdown("<h4 style='color: #EF4444; margin:0;'>Danger Zone</h4>", unsafe_allow_html=True)
    st.caption("These actions delete history permanently. Double-check before confirming.")
    
    st.markdown("<hr style='margin: 0.5rem 0; border-color: rgba(255,255,255,0.05);'/>", unsafe_allow_html=True)
    
    st.markdown("**Monthly Reset**")
    st.caption("Clears all expenses/deposit lists to start fresh, but keeps your current wallet balance.")
    if st.button("Confirm Monthly Reset", key="monthly_reset_btn_danger", type="secondary"):
        monthly_reset()
        st.success("Ledger reset for new month!")
        st.rerun()
        
    st.markdown("<hr style='margin: 0.5rem 0; border-color: rgba(255,255,255,0.05);'/>", unsafe_allow_html=True)
    
    st.markdown("**Delete Whole Ledger (Full Reset)**")
    st.caption("Erases all transactions, deletes all logs, and resets wallet balance back to ₹0.00.")
    if st.button("Confirm Reset All Data", key="full_reset_btn_danger", type="primary"):
        clear_all_data()
        st.success("All data erased!")
        st.rerun()

# MAIN CONTENT - TABS Setup
tab_analytics, tab_expenses, tab_deposits = st.tabs([
    "📊 Analytics Dashboard", 
    "💸 Expense Ledger",
    "📥 Deposit Ledger"
])

# Fetch data
expenses_df = get_expenses_df()
deposits_df = get_deposits_df()

# TAB 1: ANALYTICS DASHBOARD
with tab_analytics:
    if expenses_df.empty:
        st.info("No expense data available. Use the sidebar to log a new expense!")
    else:
        # Prepare timeseries and aggregates
        expenses_df['date_dt'] = pd.to_datetime(expenses_df['date'])
        today_dt = pd.Timestamp.now().normalize()
        
        # Calculate key metrics
        total_spend = expenses_df['amount'].sum()
        
        # Last 7 days spend
        last_7_days = today_dt - pd.Timedelta(days=6)
        weekly_spend = expenses_df[expenses_df['date_dt'] >= last_7_days]['amount'].sum()
        
        # Last 30 days spend
        last_30_days = today_dt - pd.Timedelta(days=29)
        monthly_spend = expenses_df[expenses_df['date_dt'] >= last_30_days]['amount'].sum()
        
        # Average daily spend calculation
        min_date = expenses_df['date_dt'].min()
        max_date = expenses_df['date_dt'].max()
        days_range = max((max_date - min_date).days + 1, 1)
        avg_daily_spend = total_spend / days_range
        
        # Display Key Metrics in Grid Cards
        col_m1, col_m2, col_m3, col_m4 = st.columns(4)
        
        with col_m1:
            st.markdown(f"""
            <div class="metric-card">
                <div style="font-size:0.8rem; font-weight:600; color:#9CA3AF; text-transform:uppercase; letter-spacing:1px;">Total All-Time Spend</div>
                <div style="font-size:1.85rem; font-weight:800; color:#FFFFFF; margin-top:5px;">₹{total_spend:,.2f}</div>
            </div>
            """, unsafe_allow_html=True)
            
        with col_m2:
            st.markdown(f"""
            <div class="metric-card">
                <div style="font-size:0.8rem; font-weight:600; color:#9CA3AF; text-transform:uppercase; letter-spacing:1px;">Weekly Spend (Last 7d)</div>
                <div style="font-size:1.85rem; font-weight:800; color:#EF4444; margin-top:5px;">₹{weekly_spend:,.2f}</div>
            </div>
            """, unsafe_allow_html=True)

        with col_m3:
            st.markdown(f"""
            <div class="metric-card">
                <div style="font-size:0.8rem; font-weight:600; color:#9CA3AF; text-transform:uppercase; letter-spacing:1px;">Monthly Spend (Last 30d)</div>
                <div style="font-size:1.85rem; font-weight:800; color:#3B82F6; margin-top:5px;">₹{monthly_spend:,.2f}</div>
            </div>
            """, unsafe_allow_html=True)

        with col_m4:
            st.markdown(f"""
            <div class="metric-card">
                <div style="font-size:0.8rem; font-weight:600; color:#9CA3AF; text-transform:uppercase; letter-spacing:1px;">Average Daily Spend</div>
                <div style="font-size:1.85rem; font-weight:800; color:#10B981; margin-top:5px;">₹{avg_daily_spend:,.2f}</div>
            </div>
            """, unsafe_allow_html=True)
        
        st.markdown("<br>", unsafe_allow_html=True)
        
        # Setup Plots
        col_c1, col_c2 = st.columns([1, 1])
        
        # Pie Chart Grouping
        cat_df = expenses_df.groupby('category')['amount'].sum().reset_index()
        cat_df['percentage'] = (cat_df['amount'] / total_spend * 100).round(2)
        
        # Area/Trend Chart Grouping
        daily_df = expenses_df.groupby('date')['amount'].sum().reset_index().sort_values('date')
        
        with col_c1:
            st.markdown("<h3 style='font-size:1.2rem; font-weight:700; color:#FFFFFF;'>Category Breakdown</h3>", unsafe_allow_html=True)
            # Plotly Pie Chart
            fig_pie = px.pie(
                cat_df,
                values='amount',
                names='category',
                hole=0.45,
                color_discrete_sequence=px.colors.qualitative.Bold
            )
            fig_pie.update_layout(
                paper_bgcolor='rgba(0,0,0,0)',
                plot_bgcolor='rgba(0,0,0,0)',
                font_color='#E5E7EB',
                legend=dict(orientation="h", yanchor="bottom", y=-0.15, xanchor="center", x=0.5),
                margin=dict(t=10, b=10, l=10, r=10),
                height=350
            )
            fig_pie.update_traces(textposition='inside', textinfo='percent+label')
            st.plotly_chart(fig_pie, use_container_width=True)
            
        with col_c2:
            st.markdown("<h3 style='font-size:1.2rem; font-weight:700; color:#FFFFFF;'>Spending Timeline</h3>", unsafe_allow_html=True)
            # Plotly Bar / Area Chart
            fig_timeline = px.bar(
                daily_df,
                x='date',
                y='amount',
                labels={'date': 'Date', 'amount': 'Total Daily Spend (₹)'},
                color_discrete_sequence=['#3B82F6']
            )
            fig_timeline.update_layout(
                paper_bgcolor='rgba(0,0,0,0)',
                plot_bgcolor='rgba(0,0,0,0)',
                font_color='#E5E7EB',
                xaxis=dict(showgrid=False, title_font=dict(size=12)),
                yaxis=dict(showgrid=True, gridcolor='#1E293B', title_font=dict(size=12)),
                margin=dict(t=20, b=20, l=10, r=10),
                height=350
            )
            st.plotly_chart(fig_timeline, use_container_width=True)
            
        st.markdown("<br><hr style='border-color:#1E293B;'/><br>", unsafe_allow_html=True)
        
        # Category Breakdown Table
        st.markdown("<h3 style='font-size:1.2rem; font-weight:700; color:#FFFFFF; margin-bottom:1rem;'>Category Summary Table</h3>", unsafe_allow_html=True)
        
        # Format table representation
        table_df = cat_df.sort_values(by='amount', ascending=False).copy()
        table_df.columns = ['Category', 'Total Spent (₹)', 'Percentage (%)']
        table_df['Total Spent (₹)'] = table_df['Total Spent (₹)'].map('₹{:,.2f}'.format)
        table_df['Percentage (%)'] = table_df['Percentage (%)'].map('{:.2f}%'.format)
        
        st.dataframe(
            table_df,
            width="stretch",
            hide_index=True
        )

# TAB 2: EXPENSE TRANSACTION MANAGEMENT
with tab_expenses:
    if expenses_df.empty:
        st.info("No expense history. Use the sidebar to log a new expense!")
    else:
        st.markdown("<h3 style='font-size:1.2rem; font-weight:700; color:#FFFFFF;'>Expense Ledger</h3>", unsafe_allow_html=True)
        st.markdown("<p style='font-size:0.9rem; color:#9CA3AF; margin-bottom:1rem;'>Modify values inside the cells or select a row and hit the <b>Delete</b> key. Remember to click <b>Apply Changes</b> to save your updates.</p>", unsafe_allow_html=True)
        
        # Convert date to date format for Streamlit Date Editor
        editor_df = expenses_df[['id', 'amount', 'category', 'date', 'notes']].copy()
        editor_df['date'] = pd.to_datetime(editor_df['date']).dt.date
        
        # Render the editable grid
        grid_data = st.data_editor(
            editor_df,
            key="expense_grid",
            num_rows="dynamic",
            column_config={
                "id": st.column_config.NumberColumn("ID", disabled=True),
                "amount": st.column_config.NumberColumn("Amount (₹)", min_value=0.01, format="₹%.2f", required=True),
                "category": st.column_config.SelectboxColumn("Category", options=CATEGORIES, required=True),
                "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD", required=True),
                "notes": st.column_config.TextColumn("Notes / Description")
            },
            width="stretch"
        )
        
        # Capture grid modifications
        modifications = st.session_state.get("expense_grid", {})
        has_grid_changes = (
            len(modifications.get("edited_rows", {})) > 0 or
            len(modifications.get("deleted_rows", [])) > 0 or
            len(modifications.get("added_rows", [])) > 0
        )
        
        col_act1, col_act2, _ = st.columns([1, 1, 4])
        with col_act1:
            apply_btn = st.button("Apply Changes", disabled=not has_grid_changes, key="apply_grid_btn", type="primary")
        with col_act2:
            discard_btn = st.button("Discard Changes", disabled=not has_grid_changes, key="discard_grid_btn")
            
        if apply_btn:
            success, message = apply_grid_updates(editor_df, modifications)
            if success:
                st.success("Ledger changes applied successfully!")
                st.rerun()
            else:
                st.error(f"Error applying changes: {message}")
                
        if discard_btn:
            st.rerun()

# TAB 3: DEPOSIT TRANSACTION MANAGEMENT
with tab_deposits:
    if deposits_df.empty:
        st.info("No deposit history. Use the sidebar to deposit funds!")
    else:
        st.markdown("<h3 style='font-size:1.2rem; font-weight:700; color:#FFFFFF;'>Deposit Ledger</h3>", unsafe_allow_html=True)
        st.markdown("<p style='font-size:0.9rem; color:#9CA3AF; margin-bottom:1rem;'>Edit your previous deposits or delete them here. Decreasing or deleting deposits will deduct funds from your wallet balance. Click <b>Apply Changes</b> to save your updates.</p>", unsafe_allow_html=True)
        
        # Convert date to date format for Streamlit Date Editor
        editor_dep_df = deposits_df[['id', 'amount', 'date', 'notes']].copy()
        editor_dep_df['date'] = pd.to_datetime(editor_dep_df['date']).dt.date
        
        # Render the editable deposits grid
        grid_dep_data = st.data_editor(
            editor_dep_df,
            key="deposits_grid",
            num_rows="dynamic",
            column_config={
                "id": st.column_config.NumberColumn("ID", disabled=True),
                "amount": st.column_config.NumberColumn("Amount (₹)", min_value=0.01, format="₹%.2f", required=True),
                "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD", required=True),
                "notes": st.column_config.TextColumn("Notes / Description")
            },
            width="stretch"
        )
        
        # Capture grid modifications
        dep_modifications = st.session_state.get("deposits_grid", {})
        has_dep_changes = (
            len(dep_modifications.get("edited_rows", {})) > 0 or
            len(dep_modifications.get("deleted_rows", [])) > 0 or
            len(dep_modifications.get("added_rows", [])) > 0
        )
        
        col_dep_act1, col_dep_act2, _ = st.columns([1, 1, 4])
        with col_dep_act1:
            apply_dep_btn = st.button("Apply Changes", disabled=not has_dep_changes, key="apply_dep_btn", type="primary")
        with col_dep_act2:
            discard_dep_btn = st.button("Discard Changes", disabled=not has_dep_changes, key="discard_dep_btn")
            
        if apply_dep_btn:
            success, message = apply_deposit_grid_updates(editor_dep_df, dep_modifications)
            if success:
                st.success("Deposit ledger changes applied successfully!")
                st.rerun()
            else:
                st.error(f"Error applying changes: {message}")
                
        if discard_dep_btn:
            st.rerun()
