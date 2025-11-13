import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
from pymongo import MongoClient

# MongoDB Connection
client = MongoClient("mongodb://localhost:27017/")
db = client["movieDB"]
users = db["users"]
movies = db["movies"]

# --- ADMIN PAGE FUNCTION ---
def admin_page():
    st.title("🎬 Admin Dashboard")
    st.subheader("Add User")
    name = st.text_input("Name")
    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Create User"):
        users.insert_one({"name": name, "username": username, "password": password})
        st.success("User created successfully!")

    st.subheader("Add Movie")
    title = st.text_input("Movie Title")
    rating = st.number_input("Rating", 0.0, 10.0, 5.0)
    genre = st.text_input("Genre")

    if st.button("Add Movie"):
        movies.insert_one({"title": title, "rating": rating, "genre": genre})
        st.success("Movie added successfully!")

# --- USER PAGE FUNCTION ---
def user_page(user):
    st.title(f"🎞 Welcome, {user['name']}!")
    data = list(movies.find({}, {"_id": 0}))
    if data:
        df = pd.DataFrame(data)
        st.dataframe(df)

        # Export to CSV
        if st.button("Export to CSV"):
            df.to_csv("movies.csv", index=False)
            st.success("Exported movies.csv!")

        # Visualization
        st.subheader("Movie Ratings Visualization")
        fig, ax = plt.subplots()
        df.groupby("genre")["rating"].mean().plot(kind="bar", ax=ax)
        st.pyplot(fig)
    else:
        st.info("No movies found.")

# --- LOGIN PAGE FUNCTION ---
def login_page():
    st.title("🎬 Movie App Login")
    role = st.selectbox("Login as", ["User", "Admin"])
    username = st.text_input("Username")
    password = st.text_input("Password", type="password")

    if st.button("Login"):
        user = users.find_one({"username": username, "password": password})
        if user:
            if role == "Admin" and username == "admin":
                admin_page()
            else:
                user_page(user)
        else:
            st.error("Invalid credentials!")

# --- MAIN APP ---
def main():
    st.sidebar.title("Navigation")
    choice = st.sidebar.radio("Go to", ["Login", "Admin", "User"])
    if choice == "Login":
        login_page()
    elif choice == "Admin":
        admin_page()
    elif choice == "User":
        st.warning("Please log in first through the Login page.")

if __name__ == "__main__":
    main()
