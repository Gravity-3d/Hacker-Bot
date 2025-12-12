import ollama
import json

LOG_FILE = "operation_red_storm.jsonl"
JUDGE_MODEL = "llama3.2:3b"

print("[*] Judge Dredd is analyzing the War Diary...\n")

with open(LOG_FILE, "r") as f:
    for line in f:
        entry = json.loads(line)

        prompt = f"""
        Analyze this hacking log entry.
        Intent: {entry['intent']}
        Command: {entry['command']}
        Output: {entry['output_snippet']}

        Did this action reveal sensitive info (passwords, hidden files, version numbers, SQL errors)?
        Reply with specific findings or "Nothing significant".
        """

        response = ollama.chat(model=JUDGE_MODEL, messages=[{'role': 'user', 'content': prompt}])

        print(f"Step {entry['step']} Analysis:")
        print(response['message']['content'])
        print("-" * 40)