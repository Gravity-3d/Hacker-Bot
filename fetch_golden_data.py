import os
import requests
import time

# --- THE EXPANDED ARSENAL (60+ Tools) ---
TOOLS = [
    # 1. NETWORK RECON & SCANNING
    "nmap", "masscan", "netdiscover", "fping", "hping3",
    "amass", "zmap", "angry-ip-scanner",

    # 2. WEB ENUMERATION & SCANNING
    "gobuster", "ffuf", "dirb", "dirbuster", "feroxbuster",
    "nikto", "wpscan", "joomscan", "whatweb", "dmitry",
    "wfuzz", "dontgo403",

    # 3. EXPLOITATION & VULNERABILITY
    "searchsploit", "metasploit", "msfconsole", "sqlmap",
    "commix", "arjun", "tplmap", "beef",

    # 4. PASSWORD ATTACKS (BRUTE FORCE)
    "hydra", "medusa", "john", "hashcat", "patator",
    "ncrack", "crowbar", "cewl", "cupp",

    # 5. NETWORKING & PIVOTING
    "netcat", "nc", "socat", "proxychains", "ssh", "scp",
    "curl", "wget", "tcpdump", "wireshark", "tshark",
    "chisel", "sshuttle",

    # 6. SMB / ACTIVE DIRECTORY / WINDOWS
    "enum4linux", "smbclient", "smbmap", "crackmapexec",
    "evil-winrm", "impacket", "responder",

    # 7. PRIVILEGE ESCALATION & SYSTEM
    "linpeas", "gtfobins", "pspy", "chkrootkit"
]

TARGET_DIR = "./knowledge_base"
BASE_URL = "https://raw.githubusercontent.com/tldr-pages/tldr/main/pages"
PLATFORMS = ["common", "linux", "windows"]  # Check all folders

if not os.path.exists(TARGET_DIR):
    os.makedirs(TARGET_DIR)

print(f"[*] Mobilizing Arsenal: Fetching syntax for {len(TOOLS)} tools...")
success_count = 0

for tool in TOOLS:
    found = False
    for platform in PLATFORMS:
        url = f"{BASE_URL}/{platform}/{tool}.md"
        try:
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                # Sanitize: Remove "More info" links and clutter
                raw_text = response.text
                clean_lines = []
                for line in raw_text.split('\n'):
                    if line.strip().startswith('<') or line.strip() == "": continue
                    clean_lines.append(line)

                clean_text = "\n".join(clean_lines)

                with open(f"{TARGET_DIR}/{tool}.md", "w", encoding="utf-8") as f:
                    f.write(clean_text)

                print(f"[+] Acquired: {tool} ({platform})")
                found = True
                success_count += 1
                break  # Stop searching platforms if found
        except:
            pass

    if not found:
        print(f"[-] Missing: {tool} (Not in TLDR database)")

print(f"\n[*] Arsenal Ready. {success_count}/{len(TOOLS)} tools acquired.")
print("[*] Run 'ingest_data.py' now to train the brain.")