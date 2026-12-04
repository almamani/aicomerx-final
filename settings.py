import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI


PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")

if not os.getenv("OPENAI_API_KEY", "").strip():
    raise ValueError("Falta OPENAI_API_KEY. Configurala en el archivo .env.")

chat_model = os.getenv("OPENAI_CHAT_MODEL", "").strip()
if not chat_model:
    raise ValueError("Falta OPENAI_CHAT_MODEL. Consultá el archivo .env.example.")

llm = ChatOpenAI(model=chat_model, temperature=0)
