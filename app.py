print("✅ app.py started successfully")

import os
import faiss
import numpy as np
from flask import Flask, request, jsonify, render_template
from PyPDF2 import PdfReader
from openai import OpenAI
import tiktoken
from dotenv import load_dotenv
from pathlib import Path

# =============== .env Loader (قوي ضد مشاكل الترميز) ===============
BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"

def robust_load_env(env_path: Path) -> str:
    """يحاول تحميل OPENAI_API_KEY حتى لو الملف UTF-16 أو فيه BOM/مسافات/اقتباسات"""
    # 1) جرّب python-dotenv مع خيارات واضحة
    if env_path.exists():
        try:
            load_dotenv(dotenv_path=env_path, override=True, verbose=False, encoding="utf-8")
        except TypeError:
            # إصدارات قديمة لا تدعم encoding
            load_dotenv(dotenv_path=env_path, override=True, verbose=False)
    api = (os.getenv("OPENAI_API_KEY") or "").strip().strip('"').strip("'")
    if api:
        return api

    # 2) قراءة يدوية مع عدة ترميزات شائعة
    encodings = ["utf-8", "utf-8-sig", "cp1256", "cp1252", "utf-16", "utf-16-le", "utf-16-be"]
    for enc in encodings:
        try:
            txt = env_path.read_text(encoding=enc, errors="ignore")
        except Exception:
            continue
        for raw in txt.splitlines():
            line = raw.strip().replace("\uFEFF", "")  # إزالة BOM إن وجدت
            if not line or line.startswith("#"):
                continue
            if line.startswith("OPENAI_API_KEY"):
                # يدعم صيَغ مثل: OPENAI_API_KEY = "sk-...."
                parts = line.split("=", 1)
                if len(parts) == 2:
                    val = parts[1].strip().strip('"').strip("'")
                    if val:
                        os.environ["OPENAI_API_KEY"] = val
                        return val
    return ""

if ENV_PATH.exists():
    print(f"📄 .env found at: {ENV_PATH}")
else:
    print(f"❌ .env NOT found at: {ENV_PATH}")

api_key = robust_load_env(ENV_PATH)
if api_key:
    print("🔑 OpenAI API key loaded.")
else:
    print("⚠️ OPENAI_API_KEY not loaded from .env")

# =============== Flask & Project Paths ===============
app = Flask(__name__)
client = OpenAI(api_key=api_key) if api_key else None

INDEX_FILE = BASE_DIR / "faiss_index.bin"
CHUNKS_FILE = BASE_DIR / "chunks.npy"
PDF_FOLDER = BASE_DIR / "pdfs"

# =============== PDF utils ===============
def load_pdfs(folder_path: Path = PDF_FOLDER):
    texts = []
    if not folder_path.exists():
        print(f"⚠️ pdfs folder not found at: {folder_path}")
        return texts
    pdf_files = [p for p in folder_path.iterdir() if p.suffix.lower() == ".pdf"]
    print(f"🗂️ PDFs found: {len(pdf_files)}")
    for f in pdf_files:
        try:
            reader = PdfReader(str(f))
            for page in reader.pages:
                text = (page.extract_text() or "").strip()
                if text:
                    texts.append(text)
        except Exception as e:
            print(f"⚠️ Failed to read {f.name}: {e}")
    print(f"📝 Total page-text blocks: {len(texts)}")
    return texts

def chunk_text(text, chunk_size=1000, overlap=200):
    enc = tiktoken.get_encoding("cl100k_base")
    tokens = enc.encode(text)
    chunks, step = [], max(1, chunk_size - overlap)
    for i in range(0, len(tokens), step):
        piece = enc.decode(tokens[i:i + chunk_size]).strip()
        if piece:
            chunks.append(piece)
    return chunks

# =============== FAISS build/load (محمي) ===============
def create_or_load_faiss():
    if INDEX_FILE.exists() and CHUNKS_FILE.exists():
        print("✅ Loading cached FAISS index...")
        index = faiss.read_index(str(INDEX_FILE))
        chunk_list = np.load(str(CHUNKS_FILE), allow_pickle=True).tolist()
        print(f"📦 Cached chunks: {len(chunk_list)}")
        return index, chunk_list

    if client is None:
        print("⚠️ No OpenAI client. Skipping FAISS build.")
        return None, []

    pdf_texts = load_pdfs(PDF_FOLDER)
    if not pdf_texts:
        print("⚠️ No PDF texts found. Skipping FAISS build.")
        return None, []

    all_chunks = []
    for t in pdf_texts:
        all_chunks.extend(chunk_text(t))
    print(f"🔪 Total chunks: {len(all_chunks)}")
    if not all_chunks:
        print("⚠️ No chunks to embed. Skipping FAISS build.")
        return None, []

    embeddings = []
    for ch in all_chunks:
        try:
            emb = client.embeddings.create(model="text-embedding-3-small", input=ch).data[0].embedding
            embeddings.append(emb)
        except Exception as e:
            print(f"⚠️ Embedding failed for a chunk: {e}")

    if not embeddings:
        print("⚠️ No embeddings produced. Skipping FAISS build.")
        return None, []

    dim = len(embeddings[0])
    index = faiss.IndexFlatL2(dim)
    index.add(np.array(embeddings, dtype="float32"))
    faiss.write_index(index, str(INDEX_FILE))
    np.save(str(CHUNKS_FILE), np.array(all_chunks, dtype=object))
    print("✅ FAISS index built & saved.")
    return index, all_chunks

index, chunk_list = create_or_load_faiss()

# =============== RAG Answer ===============
def retrieve_answer(user_query: str):
    if not user_query or not user_query.strip():
        return "⚠️ اكتب سؤالك أولًا."
    if client is None:
        return "⚠️ لا يوجد مفتاح OpenAI صالح. ضع المفتاح في ملف .env تحت OPENAI_API_KEY."
    if index is None or not chunk_list:
        return "⚠️ قاعدة المعرفة غير جاهزة. ضع PDF داخل مجلد pdfs ثم أعد التشغيل."

    try:
        q_emb = client.embeddings.create(model="text-embedding-3-small", input=user_query).data[0].embedding
    except Exception as e:
        return f"⚠️ فشل إنشاء embedding للسؤال: {e}"

    q_vec = np.array([q_emb], dtype="float32")
    _, idxs = index.search(q_vec, k=3)
    ctx_parts = [chunk_list[i] for i in idxs[0] if 0 <= i < len(chunk_list)]
    context = "\n".join(ctx_parts) if ctx_parts else "No context."

    prompt = f"""You are a helpful assistant that answers strictly from the provided context.

Context:
{context}

Question:
{user_query}

If the answer cannot be found in the context, say you don't find it in the PDFs."""
    try:
        completion = client.chat.completions.create(
            model="gpt-4-turbo",
            messages=[
                {"role": "system", "content": "Answer ONLY using the PDF context when possible."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"⚠️ فشل إنشاء الإجابة من النموذج: {e}"

# =============== Flask Routes ===============
@app.route("/")
def index_page():
    try:
        return render_template("index.html")
    except Exception:
        return "<h2>RAG Chatbot is running. POST to /ask with JSON {'query': '...'}.</h2>"

@app.route("/ask", methods=["POST"])
def ask():
    data = request.get_json(silent=True) or {}
    query = data.get("query", "")
    return jsonify({"answer": retrieve_answer(query)})

print("🚀 Flask server is starting...")
if __name__ == "__main__":
    app.run(debug=True)
