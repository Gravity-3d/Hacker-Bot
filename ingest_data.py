import os
import time
import shutil
import gc
from tqdm import tqdm
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma

# --- CONFIGURATION ---
DATA_FOLDER = "./knowledge_base"
DB_PATH = "./chroma_db"
EMBEDDING_MODEL = "nomic-embed-text"

# SAFETY SETTINGS
BATCH_SIZE = 5  # Very low to prevent crashes
DELAY_PER_BATCH = 0.05 # Wait time between batches (seconds)


def is_garbage(text):
    """
    Detects if a chunk is likely a hex dump, base64 blob, or minified code
    that will crash the tokenizer.
    """
    if len(text) == 0: return True
    # If the text has no spaces for 300 chars, it's likely a binary blob
    if len(text) > 300 and " " not in text[:300]:
        return True
    return False


def load_documents(source_dir):
    documents = []
    files_to_process = []

    print(f"[*] Scanning '{source_dir}' recursively...")

    for root, dirs, files in os.walk(source_dir):
        dirs[:] = [d for d in dirs if not d.startswith('.')]  # Ignore .git

        for file in files:
            file_path = os.path.join(root, file)
            # Check for 0KB files
            if os.path.getsize(file_path) == 0: continue

            if file.endswith(".pdf"):
                files_to_process.append((file_path, "pdf"))
            elif file.endswith(".md"):
                if file.lower() not in ["summary.md", "readme.md", "license.md", "license"]:
                    files_to_process.append((file_path, "md"))

    print(f"[*] Found {len(files_to_process)} valid documents.")

    # Process files
    for file_path, file_type in tqdm(files_to_process, desc="Loading Files"):
        try:
            if file_type == "pdf":
                loader = PyPDFLoader(file_path)
                docs = loader.load()
            else:
                # Try UTF-8, fallback to autodetect
                try:
                    loader = TextLoader(file_path, encoding='utf-8')
                    docs = loader.load()
                except:
                    loader = TextLoader(file_path, autodetect_encoding=True)
                    docs = loader.load()

            # Add metadata and filter garbage immediately
            valid_docs = []
            for doc in docs:
                doc.metadata["source"] = os.path.basename(file_path)
                # Simple sanity check before splitting
                if not is_garbage(doc.page_content):
                    valid_docs.append(doc)

            documents.extend(valid_docs)

        except Exception:
            pass  # Skip bad files silently

    return documents


def ingest():
    docs = load_documents(DATA_FOLDER)
    if not docs: return

    print(f"[*] Loaded {len(docs)} valid pages. Splitting text...")

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=100,
        length_function=len,
        separators=["\n## ", "\n# ", "\n", " ", ""]
    )
    chunks = text_splitter.split_documents(docs)

    # Final garbage collection filter on chunks
    clean_chunks = [c for c in chunks if not is_garbage(c.page_content)]

    print(f"[*] Created {len(clean_chunks)} clean chunks (Filtered out {len(chunks) - len(clean_chunks)} bad ones).")

    print(f"[*] Initializing {EMBEDDING_MODEL}...")
    embeddings = OllamaEmbeddings(model=EMBEDDING_MODEL)

    print(f"[*] Embedding into ChromaDB (Safe Mode: Batch={BATCH_SIZE})...")

    vector_store = None
    total_chunks = len(clean_chunks)

    # Loop with Progress Bar
    for i in tqdm(range(0, total_chunks, BATCH_SIZE), desc="Embedding"):
        batch = clean_chunks[i: i + BATCH_SIZE]

        retry_count = 0
        max_retries = 3
        success = False

        while not success and retry_count < max_retries:
            try:
                if vector_store is None and not os.path.exists(DB_PATH) and i == 0:
                    vector_store = Chroma.from_documents(
                        documents=batch,
                        embedding=embeddings,
                        persist_directory=DB_PATH
                    )
                else:
                    if vector_store is None:
                        vector_store = Chroma(persist_directory=DB_PATH, embedding_function=embeddings)
                    vector_store.add_documents(batch)

                success = True
                # CRITICAL: Wait to let GPU/Ollama cool down
                time.sleep(DELAY_PER_BATCH)

            except Exception as e:
                retry_count += 1
                error_msg = str(e)
                # If it's the "connection closed" error, wait longer
                wait_time = 10 if "forcibly closed" in error_msg else 2
                print(f"\n[!] Error on batch {i}. Waiting {wait_time}s to retry ({retry_count}/{max_retries})...")
                time.sleep(wait_time)

                # If Ollama crashed hard, we need to hope it auto-restarts or user restarts it.
                # In safe mode, if we fail 3 times, we SKIP the batch to save the run.

        if not success:
            print(f"\n[X] SKIPPING BATCH starting at {i} due to persistent errors (Likely a Poison Pill chunk).")
            # Force garbage collection
            gc.collect()

    print(f"\n[+] Success! Knowledge Base built at: {os.path.abspath(DB_PATH)}")


if __name__ == "__main__":
    ingest()