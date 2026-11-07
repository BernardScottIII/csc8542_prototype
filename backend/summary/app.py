# app.py

import sqlite3
import smtplib

from email.mime.text import MIMEText

from fastapi import FastAPI

from dataClient import get_injury_reports
from summaryAPI import (
    router as summary_router,
    generate_summary
)

app = FastAPI(
    title="NFL Injury Notification Service",
    version="1.0"
)

app.include_router(summary_router)


DATABASE_FILE = "users.db"


def initialize_database():

    conn = sqlite3.connect(DATABASE_FILE)

    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            email TEXT NOT NULL,
            favorite_player TEXT
        )
    """)

    conn.commit()
    conn.close()


def get_users():

    conn = sqlite3.connect(DATABASE_FILE)

    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()

    cursor.execute("""
        SELECT *
        FROM users
    """)

    users = cursor.fetchall()

    conn.close()

    return users


def send_email(recipient, summary):

    message = MIMEText(summary)

    message["Subject"] = "NFL Injury Update"

    message["From"] = "alerts@nflprototype.local"

    message["To"] = recipient

    with smtplib.SMTP("mailpit", 1025) as smtp:
        smtp.send_message(message)


@app.post("/process")
async def process_reports():

    reports = get_injury_reports()

    summary = generate_summary(reports)

    users = get_users()

    sent_count = 0

    for user in users:

        send_email(
            user["email"],
            summary
        )

        sent_count += 1

    return {
        "reports_processed": len(reports),
        "emails_sent": sent_count,
        "summary": summary
    }


@app.get("/")
async def root():

    return {
        "service": "NFL Injury Notification Service",
        "status": "running"
    }

from contextlib import asynccontextmanager
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup code
    initialize_database()

    yield

    # Shutdown code (optional)
    pass


app = FastAPI(
    title="NFL Injury Notification Service",
    version="1.0",
    lifespan=lifespan
)

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )