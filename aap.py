from pickletools import pylong
import streamlit as st
from pymongo import MongoClient, ReturnDocument
import pandas as pd
import hashlib
from datetime import datetime, timedelta
import time

# -------------------------
# Helper functions
# -------------------------
def hash_pin(pin: str) -> str:


def get_db():
    # expects secrets: {"mongodb_uri": "...", "mongodb_db": "walletDB", "admin_passcode": "xxx"}
    uri = st.secrets["mongodb_uri"]
    dbname = st.secrets.get("mongodb_db", "walletDB")
    client = MongoClient(uri)
    return client[dbname]

def ensure_indexes(db):
    db.users.create_index("mobile", unique=True)
    db.reminders.create_index([("user_mobile", 1), ("time", 1)])

# -------------------------
# Business logic functions
# -------------------------
def register_user(db, name, mobile, pin):
    users = db.users
    hashed = hash_pin(pin)
    doc = {
        "name": name,
        "mobile": mobile,
        "pin_hashed": hashed,
        "balance": 0.0,
        "created_at": datetime.utcnow()
    }
    try:
        users.insert_one(doc)
        return True, "Registered successfully."
    except Exception as e:
        return False, f"Registration failed: {str(e)}"

def authenticate(db, mobile, pin):
    user = db.users.find_one({"mobile": mobile})
    if not user:
        return False, "No such mobile registered.", None
    if user.get("pin_hashed") != hash_pin(pin):
        return False, "Incorrect PIN.", None
    return True, "Authenticated", user

def get_user_by_mobile(db, mobile):
    return db.users.find_one({"mobile": mobile})

def change_balance(db, mobile, delta, reason=None):
    """Atomically modify a user's balance. delta can be negative."""
    users = db.users
    # Only allow withdrawal if sufficient funds
    if delta < 0:
        res = users.find_one_and_update(
            {"mobile": mobile, "balance": {"$gte": -delta}},
            {"$inc": {"balance": delta}, "$push": {"transactions": {"time": datetime.utcnow(), "delta": delta, "reason": reason}}},
            return_document=ReturnDocument.AFTER
        )
        if res:
            return True, res
        else:
            return False, "Insufficient funds."
    else:
        res = users.find_one_and_update(
            {"mobile": mobile},
            {"$inc": {"balance": delta}, "$push": {"transactions": {"time": datetime.utcnow(), "delta": delta, "reason": reason}}},
            return_document=ReturnDocument.AFTER
        )
        if res:
            return True, res
        else:
            return False, "User not found."

def transfer(db, from_mobile, to_mobile, amount):
    if amount <= 0:
        return False, "Amount must be positive."
    # Ensure recipient exists
    if not get_user_by_mobile(db, to_mobile):
        return False, "Recipient not found."
    # Withdraw from sender
    ok, res = change_balance(db, from_mobile, -amount, reason=f"Transfer to {to_mobile}")
    if not ok:
        return False, res
    # Credit recipient
    ok2, res2 = change_balance(db, to_mobile, amount, reason=f"Transfer from {from_mobile}")
    if not ok2:
        # rollback sender credit (attempt)
        change_balance(db, from_mobile, amount, reason="Rollback failed transfer")
        return False, "Transfer failed during credit; rolled back."
    return True, "Transfer successful."

def add_reminder(db, user_mobile, title, when_dt):
    db.reminders.insert_one({"user_mobile": user_mobile, "title": title, "time": when_dt, "created_at": datetime.utcnow(), "done": False})
    return True

def get_due_reminders(db, user_mobile):
    now = datetime.utcnow()
    return list(db.reminders.find({"user_mobile": user_mobile, "time": {"$lte": now}, "done": False}, {"_id":0}))

def mark_reminder_done(db, user_mobile, title, time_val):
    db.reminders.update_one({"user_mobile": user_mobile, "title": title, "time": time_val}, {"$set": {"done": True}})

# -------------------------
# UI sections
# -------------------------
def register_ui(db):
    st.header("Create an account")
    name = st.text_input("Full name")
    mobile = st.text_input("Mobile number (unique, e.g. +911234567890)")
    pin = st.text_input("Set 4-digit PIN", type="password")
    if st.button("Register"):
        if not (name and mobile and pin):
            st.error("Complete all fields.")
            return
        if len(pin) < 4:
            st.warning("Use a PIN of at least 4 characters.")
            return
        ok, msg = register_user(db, name, mobile, pin)
        if ok:
            st.success(msg)
        else:
            st.error(msg)

def login_ui(db):
    st.header("Login")
    mobile = st.text_input("Mobile number")
    pin = st.text_input("PIN", type="password")
    if st.button("Login"):
        ok, msg, user = authenticate(db, mobile, pin)
        if ok:
            st.session_state["user_mobile"] = mobile
            st.session_state["user_name"] = user["name"]
            st.success("Logged in!")
        else:
            st.error(msg)

def user_dashboard(db, user):
    st.header(f"Welcome, {user['name']}")
    st.subheader("Balance")
    st.write(f"₹ {user.get('balance', 0.0):.2f}")

    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Send Money")
        to_mobile = st.text_input("Recipient mobile", key="to_mobile")
        amount = st.number_input("Amount", min_value=0.0, step=1.0, key="amount_send")
        if st.button("Send"):
            ok, msg = transfer(db, user["mobile"], to_mobile, float(amount))
            if ok:
                st.success(msg)
            else:
                st.error(msg)

    with col2:
        st.subheader("Pay Bill")
        # example predefined bills; in real app you'd fetch these from DB
        bills = {"Electricity": 1500.0, "Water": 300.0, "Internet": 999.0, "Rent": 8000.0}
        bill = st.selectbox("Choose bill", ["--select--"] + list(bills.keys()))
        if bill != "--select--":
            st.write("Amount:", bills[bill])
            if st.button("Pay Bill"):
                amt = bills[bill]
                ok, res = change_balance(db, user["mobile"], -amt, reason=f"Bill: {bill}")
                if ok:
                    st.success(f"Paid {bill} ₹{amt:.2f}")
                else:
                    st.error(res)

    st.subheader("Transaction History")
    txs = user.get("transactions", [])
    if txs:
        tx_df = pd.DataFrame(txs)
        st.dataframe(tx_df.sort_values(by="time", ascending=False).assign(time=lambda d: d["time"].astype(str)))
    else:
        st.info("No transactions yet.")

    # Reminders
    st.subheader("Reminders")
    r_title = st.text_input("Reminder title", key="r_title")
    r_time = st.date_input("Date", key="r_date")
    r_time_time = st.time_input("Time", key="r_time")
    if st.button("Add reminder"):
        when_dt = datetime.combine(r_time, r_time_time)
        add_reminder(db, user["mobile"], r_title, when_dt)
        st.success("Reminder added.")

    due = get_due_reminders(db, user["mobile"])
    if due:
        st.warning("You have due reminders!")
        for r in due:
            st.write(f"- {r['title']} at {r['time']}")
            if st.button(f"Mark done: {r['title']}_{r['time']}", key=f"done_{r['title']}_{r['time']}"):
                mark_reminder_done(db, user["mobile"], r['title'], r['time'])
                st.success("Marked done.")
    else:
        st.info("No due reminders.")

def admin_ui(db):
    st.header("Admin Panel")
    passcode = st.text_input("Enter admin passcode", type="password")
    if "admin_unlocked" not in st.session_state:
        st.session_state["admin_unlocked"] = False

    if st.button("Unlock admin"):
        if passcode == st.secrets["admin_passcode"]:
            st.session_state["admin_unlocked"] = True
            st.success("Admin unlocked.")
        else:
            st.error("Wrong passcode.")

    if st.session_state["admin_unlocked"]:
        st.subheader("Top-up user balance (credit)")
        mobile = st.text_input("User mobile to top-up", key="adm_mobile")
        amt = st.number_input("Amount to credit", min_value=0.0, step=1.0, key="adm_amt")
        if st.button("Top-up"):
            ok, res = change_balance(db, mobile, float(amt), reason="Admin top-up")
            if ok:
                st.success(f"Topped up {mobile} by ₹{amt:.2f}")
            else:
                st.error(res)

        st.subheader("Force payout / withdraw from user (admin)")
        mobile2 = st.text_input("User to debit", key="adm_mobile2")
        amt2 = st.number_input("Amount to debit", min_value=0.0, step=1.0, key="adm_amt2")
        if st.button("Debit user"):
            ok, res = change_balance(db, mobile2, -float(amt2), reason="Admin debit")
            if ok:
                st.success(f"Debited {mobile2} by ₹{amt2:.2f}")
            else:
                st.error(res)

        st.subheader("All Users")
        users_list = list(db.users.find({}, {"pin_hashed": 0}))
        if users_list:
            df = pd.DataFrame(users_list)
            st.dataframe(df.drop(columns=["_id"], errors="ignore"))

# -------------------------
# Main
# -------------------------
def main():
    st.set_page_config(page_title="Wallet App", layout="centered")
    db = get_db()
    ensure_indexes(db)

    st.sidebar.title("Navigation")
    menu = st.sidebar.selectbox("Menu", ["Home", "Register", "Login", "Dashboard", "Admin", "Logout"])

    if "user_mobile" in st.session_state and st.session_state["user_mobile"]:
        # keep user object fresh
        user = get_user_by_mobile(db, st.session_state["user_mobile"])
    else:
        user = None

    if menu == "Home":
        st.title("Simple Wallet App (internal)")
        st.write("Register with your mobile number and set a PIN. This app uses internal wallets (no bank).")
    elif menu == "Register":
        register_ui(db)
    elif menu == "Login":
        login_ui(db)
    elif menu == "Dashboard":
        if user:
            user_dashboard(db, user)
        else:
            st.warning("Please login first.")
    elif menu == "Admin":
        admin_ui(db)
    elif menu == "Logout":
        st.session_state.clear()
        st.success("Logged out.")

if __name__ == "__main__":
    main()
