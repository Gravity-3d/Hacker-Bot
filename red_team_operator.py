import ollama, paramiko, json, time, os, re, hashlib
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

# --- CONFIGURATION ---
KALI_IP = "127.0.0.1"
KALI_PORT = 2222
KALI_USER = "kali"
KALI_PASS = "kali"
TARGET_IP = "testphp.vulnweb.com"

STRATEGIST_MODEL = "qwen3:8b-q4_K_M"
CODER_MODEL = "qwen2.5-coder:1.5b"

EMBED_MODEL = "nomic-embed-text"
DB_PATH = "./chroma_db"
LOG_FILE = "operation_red_storm.jsonl"

# --- RAG ---
try:
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    vector_store = Chroma(persist_directory=DB_PATH, embedding_function=embeddings)
except:
    vector_store = None


# MODIFIED: Search RAG with the full intent for better context
def retrieve_syntax(intent):
    if not vector_store or not intent: return "No manual found."
    try:
        # Searching with the full intent gives more relevant examples
        results = vector_store.similarity_search(intent, k=1)
        return results[0].page_content.replace('\n', ' ')
    except:
        return "No manual found for this action."


# --- SSH SESSION ---
class SSHSession:
    def __init__(self):
        print(f"[*] Connecting to Kali ({KALI_IP}:{KALI_PORT})...")
        self.client = paramiko.SSHClient()
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.client.connect(KALI_IP, port=KALI_PORT, username=KALI_USER, password=KALI_PASS, timeout=15)
        self.shell = self.client.invoke_shell()
        self.sentinel = "__END_COMM__"
        time.sleep(1)
        self.shell.send("sudo killall apt apt-get dpkg > /dev/null 2>&1\n")
        time.sleep(1)
        while self.shell.recv_ready(): self.shell.recv(4096)
        self.shell.send(f'unset PROMPT_COMMAND; export PS1="{self.sentinel}"\n')
        self._read_until_sentinel()
        print("[+] Shell Ready.")

    def _read_until_sentinel(self, timeout=120):  # Increased timeout for long scans
        buffer = ""
        start = time.time()
        while True:
            if time.time() - start > timeout: return buffer + "\n[!] Command timed out."
            if self.shell.recv_ready():
                chunk = self.shell.recv(4096).decode('utf-8', errors='ignore')
                buffer += chunk
                if self.sentinel in buffer: return buffer.replace(self.sentinel, "").strip()
            time.sleep(0.1)

    def execute(self, cmd):
        ansi = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
        self.shell.send(cmd + "\n")
        raw = self._read_until_sentinel()
        return ansi.sub('', raw).strip()

    def close(self):
        self.client.close()


# --- INTELLIGENCE CORE ---

def get_strategy(history, phase, used_tools):
    system_prompt = f"Target: {TARGET_IP}. Phase: {phase}. Your job is to give the next order. MAX 8 WORDS. Banned tools: {', '.join(used_tools)}. Prohibited actions: file searching, system scanning (chkrootkit). Focus on web vulnerabilities."
    try:
        resp = ollama.chat(model=STRATEGIST_MODEL, messages=[
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': f"Log:\n{history}\n\nNext Order:"}
        ], options={'temperature': 0.3})
        return resp['message']['content'].strip().replace('"', '')
    except:
        return "Enumerate HTTP directories with gobuster"


# MODIFIED: Heavily constrained prompt to force RAG adherence
def generate_code(intent, manual):
    prompt = f"""
    You are a silent syntax translator. Your ONLY job is to convert the INTENT into a bash command based on the provided MANUAL.

    INTENT: "{intent}"
    MANUAL: "{manual}"
    TARGET: {TARGET_IP}

    CRITICAL RULES:
    1. Your output command MUST use the tool and pattern from the MANUAL.
    2. Replace placeholders like '{{target}}' or '{{url}}' with the TARGET.
    3. DO NOT invent a command. DO NOT use a tool NOT in the intent or manual. This is a critical failure.
    4. Output ONLY the single-line command. NO markdown, NO explanations.

    COMMAND:
    """
    try:
        resp = ollama.generate(model=CODER_MODEL, prompt=prompt, options={'temperature': 0.0})
        # Final cleanup just in case
        return resp['response'].strip().replace("`", "")
    except:
        return "echo 'Syntax generation failed'"


def summarize(output):
    if not output or len(output) < 50: return output.replace('\n', ' ') if output else "No output."
    prompt = f"Summarize these tool results in one sentence (e.g., 'Found /login.php', 'SQL injection confirmed', 'Command failed'):\n\n{output[:2000]}"
    try:
        resp = ollama.generate(model=CODER_MODEL, prompt=prompt, options={'temperature': 0.1})
        return resp['response'].strip()
    except:
        return "Check Output."


def load_state_from_log(log_file):
    if not os.path.exists(log_file):
        return ["Start: Mission Ready."], set(), set(), "RECON", 1, "", 0
    history, executed_hashes, used_tools = [], set(), set()
    phase, last_step, last_intent = "RECON", 0, ""
    with open(log_file, "r") as f:
        for line in f:
            try:
                entry = json.loads(line)
                cmd, summary = entry.get("cmd", ""), entry.get("result", "")
                phase, last_step = entry.get("phase", phase), entry.get("step", last_step)
                history.append(f"Phase: {phase} | Cmd: {cmd} | Result: {summary}")
                executed_hashes.add(hashlib.md5(cmd.encode()).hexdigest())
                if cmd: used_tools.add(cmd.split()[0].lower().strip())
            except (json.JSONDecodeError, IndexError):
                continue
    print(f"[*] Log file found. Resuming from Step {last_step + 1} in Phase [{phase}].")
    return history, executed_hashes, used_tools, phase, last_step + 1, last_intent, 0


# --- MAIN LOOP ---
def main():
    ssh = SSHSession()
    history, executed_hashes, used_tools, phase, start_step, last_intent, consecutive_fails = load_state_from_log(
        LOG_FILE)

    try:
        for i in range(start_step, start_step + 50):
            print(f"\n--- STEP {i} [{phase}] ---")

            # 1. BRAIN
            intent = get_strategy("\n".join(history[-3:]), phase, list(used_tools))
            print(f"[Brain] {intent}")

            # 2. COGNITIVE LOOP BREAKER
            if intent == last_intent:
                consecutive_fails += 1
                print(f"[!] Cognitive stall detected. Strike {consecutive_fails}/3.")
            else:
                consecutive_fails = 0
            last_intent = intent

            if consecutive_fails >= 3:
                print("\n[!!!] COGNITIVE LOOP DETECTED. FORCING STRATEGY SHIFT. [!!!]")
                stuck_tool = intent.split()[0].lower() if intent else ""
                if stuck_tool: used_tools.add(stuck_tool)
                alert = f"SYSTEM_ALERT: Strategy stuck on '{intent}'. Banning tool: '{stuck_tool}'."
                history.append(alert);
                print(f"[*] Injected Alert: {alert}")
                consecutive_fails = 0
                continue

            # 3. HANDS
            manual = retrieve_syntax(intent)  # Use full intent for RAG
            cmd = generate_code(intent, manual)

            # 4. ACTION GUARD & SANITIZE
            cmd_hash = hashlib.md5(cmd.encode()).hexdigest()
            if cmd_hash in executed_hashes:
                print(f"[!] Duplicate Command detected: '{cmd}'. Forcing tool switch.")
                tool_guess = cmd.split()[0].lower() if cmd else ""
                if tool_guess: used_tools.add(tool_guess)
                continue

            executed_hashes.add(cmd_hash)

            print(f"[Hands] {cmd}")

            # 5. EXECUTE
            output = ssh.execute(cmd)

            # 6. SUMMARIZE & UPDATE STATE
            summary = summarize(output)
            print(f"[Logs] {summary}")

            current_phase = phase
            history.append(f"Phase: {current_phase} | Cmd: {cmd} | Result: {summary}")

            # 7. STATE TRANSITIONS
            if phase == "RECON" and any(k in summary.lower() for k in ["80", "443", "http"]):
                print("[*] Phase Transition: RECON -> WEB_ENUM");
                phase = "WEB_ENUM";
                used_tools.clear()
            elif phase == "WEB_ENUM" and any(
                    k in summary.lower() for k in ["login", "admin", "?id=", "form", "user", "pass"]):
                print("[*] Phase Transition: WEB_ENUM -> EXPLOIT");
                phase = "EXPLOIT";
                used_tools.clear()

            with open(LOG_FILE, "a") as f:
                f.write(json.dumps(
                    {"step": i, "phase": current_phase, "intent": intent, "cmd": cmd, "result": summary}) + "\n")

    except KeyboardInterrupt:
        print("\nAborted.")
    except Exception as e:
        print(f"\n[!!!] A fatal error occurred: {e}")
    finally:
        ssh.close()


if __name__ == "__main__":
    main()