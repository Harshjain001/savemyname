import json
import re
import time
from groq import Groq
from config import GROQ_API_KEY
import pytesseract  # NEW: Tesseract fallback
from PIL import Image  # For Tesseract
import easyocr  # FIX: Import for EasyOCR
import logging 
import concurrent.futures  # FIX: Import for ThreadPoolExecutor
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)
client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None

EXTRACTION_PROMPT = """
Parse noisy OCR from business card. Fix common errors: typos ('Alendeil' → 'Alendei'), merged ('PvtLtd' → 'Pvt. Ltd.'), gapped numbers ('+91 99090 48406' → recognize as full phone), layout (name top, company bottom).

Extract (keep short, accurate):
- name: Person's full name ONLY (e.g., 'Partha Das'—exclude titles like 'Vice President')
- company: Company name (full, clean; infer from URL/domain near email, e.g., 'Simpel.ai' from 'simpel.ai' or 'https://simpel.ai')
- description: Role/title only (brief, e.g., 'Vice President Sales')
- phone: Full number (preserve +91; format +91 XX XXXX XXXX; detect country)
- email: Email

Respond ONLY with valid JSON object—no extra text, explanations, or markdown: {{"name": "value", "company": "value", "description": "value", "phone": "value", "email": "value"}}
Use "N/A" if unclear. Prioritize: Name (bold/large, top), title (under name), company (bottom/URL), phone (+digits), email (@).
2. If you cannot produce valid JSON, output short plain lines with labels (one per line) like:
   Name: Partha Das
   Company: Simpel.ai
   Description: Vice President Sales
   Phone: +91...
   Email: ...
3. If a field is missing, use "N/A".
4. Prioritize correct DESCRIPTION extraction from layout, separators (|, -, ,), or context. If input has separators like "Name | Role" or "CTO - YTech Labs", put the role in "description" and company in "company".
5. Do not use generic email providers (gmail.com, yahoo.com, outlook.com) as company.
Text: {text}
"""

PHONE_REGEX = re.compile(r'(?:\+|\b)\d+(?:[\s.-]\d+)*')
EMAIL_REGEX = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')

def tesseract_fallback(img_path, lang='eng'):
    """Tesseract OCR fallback (faster on printed text)."""
    try:
        text = pytesseract.image_to_string(Image.open(img_path), lang=lang, config='--psm 6')  # PSM 6 for uniform block
        return text.strip()
    except Exception as e:
        logger.warning(f"Tesseract fallback failed: {e}")
        return ""

def run_ocr_with_timeout(temp_path, timeout=15):
    """Run EasyOCR with timeout; fallback to Tesseract if times out."""
    def ocr_easy():
        reader = easyocr.Reader(['en'], gpu=False)
        result = reader.readtext(temp_path)
        return ' '.join([det[1] for det in result])
    
    with concurrent.futures.ThreadPoolExecutor() as executor:
        future = executor.submit(ocr_easy)
        try:
            text = future.result(timeout=timeout)
            return text
        except concurrent.futures.TimeoutError:
            logger.warning("EasyOCR timed out—trying Tesseract fallback")
            return tesseract_fallback(temp_path)

# NEW: Helper to strip common Markdown (bold/italic) from LLM outputs
def clean_markdown(text):
    """Remove Markdown bold (**text**) and italic (*text*) wrappers."""
    if not text or text == 'N/A':
        return text
    # Strip bold: **text** → text
    text = re.sub(r'\*\*(.*?)\*\*', r'\1', text)
    # Strip italic: *text* → text (non-greedy)
    text = re.sub(r'\*(.*?)\*', r'\1', text)
    return text.strip()

# Validation functions (enhanced for accuracy)
def validate_phone(phone, raw_text):
    # Remove common separators
    phone = re.sub(r'[()\s\-\.]', '', (phone or ""))
    # If direct numeric string provided
    digits = re.sub(r'[^\d]', '', phone)
    # If nothing provided try to find candidate in raw_text
    if not digits:
        candidates = [m.group(0) for m in PHONE_REGEX.finditer(raw_text or "")]
        candidates = [re.sub(r'[^\d]', '', c) for c in candidates]
        candidates = [c for c in candidates if len(c) >= 7]
        if not candidates:
            return 'N/A'
        # pick longest candidate
        digits = max(candidates, key=len)

    # Normalize common leading zeros or country code
    if digits.startswith('00'):
        digits = digits[2:]
    if digits.startswith('0') and not digits.startswith('00') and len(digits) > 10:
        # remove leading 0 for long numbers (e.g., 0XXXXXXXXXX)
        digits = digits.lstrip('0')

    # If starts with country code '91' for India
    if digits.startswith('91') and len(digits) >= 12:
        # strip the leading 91 -> remaining should be 10
        digits = digits[2:]

    # Now decide formatting by length
    if len(digits) == 10:
        # Indian formatting: +91 XX XXXX XXXX
        return f"+91 {digits[0:2]} {digits[2:6]} {digits[6:10]}"
    if len(digits) == 11 and digits.startswith('1'):
        # US-like with leading 1
        return f"+1-{digits[1:4]}-{digits[4:7]}-{digits[7:11]}"
    if len(digits) > 10 and digits.startswith('1'):
        # fallback for long US numbers
        rest = digits[1:]
        return f"+1-{rest[0:3]}-{rest[3:6]}-{rest[6:10]}"
    if len(digits) >= 7:
        # generic grouping: +<country> <first3> <next3> <rest>
        country = ""
        if len(digits) > 10:
            # heuristically pick leading digits as country
            country = digits[:-10]
            rest = digits[-10:]
            return f"+{country} {rest[0:3]} {rest[3:6]} {rest[6:]}"
        rest = digits
        if len(rest) <= 7:
            return rest
        if len(rest) <= 9:
            # split into 3-3-...
            return f"{rest[0:3]} {rest[3:6]} {rest[6:]}"
        return rest
    return 'N/A'


# Similar enhancements for other fields (name, company, desc, email—fuzzy fixes)
def validate_name(name, raw_text):
    if name == 'N/A':
        candidates = re.findall(r'\b[A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2}\b', raw_text)  # 2-3 word names
        return candidates[0] if candidates else 'N/A'
    return name.title().strip()

GENERIC_EMAIL_PROVIDERS = {"gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "icloud.com", "gmx.com"}

def _clean_company_candidate(s: str) -> str:
    s = s.strip()
    # remove common prefixes/suffixes and punctuation
    s = re.sub(r'^(www\.)', '', s, flags=re.I)
    s = s.strip(' ,.-;:')
    s = re.sub(r'\s{2,}', ' ', s)
    return s

def validate_company(company, raw_text):
    """
    Improved company detection — prefer the last meaningful line that is not email/phone/name.
    Fallback: domain-based extraction if domain is non-generic.
    """
    raw = (raw_text or "").strip()
    # 1) If LLM provided a company that looks business-like, normalize and return it
    if company and company != 'N/A':
        cand = _clean_company_candidate(company)
        # if candidate looks exactly like person's name, skip
        if re.match(r'^[A-Z][a-z]+(?:\s[A-Z][a-z]+){0,3}$', cand):
            return 'N/A'
        return cand.title()

    # 2) Split lines and filter out lines that are clearly email/phone or too short
    lines = [l.strip() for l in raw.splitlines() if l.strip()]
    filtered = []
    for l in lines:
        low = l.lower()
        # Skip lines that contain an email-like token (has '@' OR has common mail provider without dot like gmailcom)
        if '@' in l or re.search(r'\b(?:gmail|yahoo|outlook|hotmail|protonmail|icloud|gmx)\b', low):
            continue
        # Skip pure phone lines
        if PHONE_REGEX.search(l):
            continue
        # Skip short single-word lines that look like a first name
        if re.match(r'^[A-Z][a-z]+$', l):
            continue
        filtered.append(l)

    # 3) Prefer last remaining line as company if it looks business-like
    if filtered:
        cand = filtered[-1]
        cand_clean = _clean_company_candidate(cand)
        # If candidate contains common company tokens, accept it
        if any(tok in cand_clean.lower() for tok in ['pvt', 'ltd', 'inc', 'llc', 'labs', 'tech', 'solutions', 'networks', 'media', 'systems', 'corp', 'company', 'studios', 'designs', 'studio']):
            return cand_clean.title()
        # If candidate is multi-word (likely a business) and not same as detected name, accept
        if len(cand_clean.split()) >= 2:
            # avoid returning a line that is identical to the person's name
            # Compare lower-case tokens ignoring middle initials
            # (name detection: take first matching "Name" candidate from raw text)
            name_guess = validate_name('N/A', raw)
            if name_guess and cand_clean.lower() != name_guess.lower():
                return cand_clean.title()
            # If we couldn't detect name or it's different, still return it
            return cand_clean.title()

    # 4) If still missing, attempt to get domain from email if domain isn't generic
    email_match = EMAIL_REGEX.search(raw)
    if email_match:
        domain = email_match.group(0).split('@')[-1].lower()
        domain = domain.strip().strip('.')
        parts = domain.split('.')
        dom = '.'.join(parts[-2:]) if len(parts) >= 2 else domain
        if dom not in GENERIC_EMAIL_PROVIDERS:
            name = dom.replace('.', ' ').replace('-', ' ').title()
            # sanity check: avoid returning very short token as company
            if len(name) > 3:
                return name

    # 5) Last fallback: scan all lines for explicit company tokens and return first match
    for l in reversed(lines):
        if any(tok in l.lower() for tok in ['pvt', 'ltd', 'inc', 'llc', 'labs', 'tech', 'solutions', 'networks', 'media', 'designs', 'studio', 'corp', 'company']):
            return _clean_company_candidate(l).title()

    return 'N/A'


ROLE_KEYWORDS = [
    'head', 'manager', 'director', 'ceo', 'founder', 'co-founder', 'lead', 'president',
    'officer', 'engineer', 'developer', 'cto', 'cfo', 'vp', 'vice', 'sales', 'marketing',
    'consultant', 'analyst', 'architect', 'research', 'principal', 'chair', 'cofounder'
]

def validate_description(desc, raw_text):
    """
    Improved description logic:
    - Prefer LLM-provided description if good.
    - Use separators (|, -, ,) to find role tokens.
    - Look for role keywords in lines.
    - If role found next to separator, return that part as description.
    """
    if desc and desc != 'N/A':
        return desc.title().strip()

    raw = (raw_text or "").strip()
    lines = [l.strip() for l in raw.splitlines() if l.strip()]

    # 1) Check lines with '|' (e.g. "Priya Malhotra | Marketing Lead")
    for l in lines:
        if '|' in l:
            parts = [p.strip() for p in l.split('|') if p.strip()]
            # Most common: "Name | Role" or "Name | Role | Company"
            if len(parts) >= 2:
                # Role is usually in the second part
                role = parts[1]
                if any(kw in role.lower() for kw in ROLE_KEYWORDS) or len(role.split()) <= 6:
                    return role.title()

    # 2) Check lines with '-' (e.g. "CTO - YTech Labs" or "Name - Role")
    for l in lines:
        if re.search(r'\s[-–—]\s', l):
            left, right = re.split(r'\s[-–—]\s', l, maxsplit=1)
            # If left looks like an acronym or short role (CTO, CEO) -> left is role
            if re.match(r'^[A-Z]{2,5}$', left.strip()) or any(k in left.lower() for k in ROLE_KEYWORDS):
                return left.strip().title()
            # If right contains role keywords -> right is role
            if any(k in right.lower() for k in ROLE_KEYWORDS):
                return re.sub(r'[\,\;]+$', '', right).title()
            # If left contains role keywords -> left is role
            if any(k in left.lower() for k in ROLE_KEYWORDS):
                return left.title()

    # 3) Check comma-separated patterns "Role, Company" or "Name, Role"
    for l in lines:
        if ',' in l:
            parts = [p.strip() for p in l.split(',') if p.strip()]
            # "Role, Company" -> role likely first
            if len(parts) >= 2:
                first = parts[0]
                if any(k in first.lower() for k in ROLE_KEYWORDS) or re.search(r'\b(?:head|manager|director|chief|lead|engineer|cto|ceo)\b', first.lower()):
                    return first.title()
                # Sometimes "Name, Role" -> try second
                second = parts[1]
                if any(k in second.lower() for k in ROLE_KEYWORDS):
                    return second.title()

    # 4) General scan for role keywords anywhere in lines
    for l in lines:
        low = l.lower()
        for kw in ROLE_KEYWORDS:
            if kw in low:
                # clean punctuation
                candidate = re.sub(r'^[\-\:\|]+', '', l)
                candidate = candidate.strip(' ,.-;:')
                # Avoid returning company-like full names
                if len(candidate.split()) <= 8:
                    return candidate.title()

    # 5) As fallback, check second line (often title sits under name)
    if len(lines) >= 2:
        second = lines[1].strip()
        if not EMAIL_REGEX.search(second) and not PHONE_REGEX.search(second) and 1 <= len(second.split()) <= 6:
            return second.title()

    return 'N/A'

def validate_email(email, raw_text):
    if EMAIL_REGEX.match(email):
        return email.lower().strip()
    match = EMAIL_REGEX.search(raw_text)
    return match.group(0).lower() if match else 'N/A'


def _try_parse_json_or_label_lines(response_text):
    response_text = response_text.strip()
    if response_text.startswith('{') and response_text.endswith('}'):
        try:
            return json.loads(response_text)
        except Exception:
            pass
    data = {}
    for line in response_text.splitlines():
        if ':' not in line:
            continue
        key, val = line.split(':', 1)
        k = key.strip().lower()
        v = val.strip()
        if k.startswith('name'):
            data['name'] = v
        elif k.startswith('company'):
            data['company'] = v
        elif k.startswith('description') or k.startswith('role') or k.startswith('title'):
            data['description'] = v
        elif k.startswith('phone'):
            data['phone'] = v
        elif k.startswith('email'):
            data['email'] = v
    return data if data else None



def is_company_valid(company: str, raw_text: str) -> bool:
    """
    Return True if company looks like a short, valid company name.
    Reject if N/A, empty, too long (>= 80 chars), contains lots of punctuation/digits,
    or is clearly a full paragraph (many words) or repeats the entire OCR.
    """
    if not company or company == 'N/A':
        return False
    s = company.strip()
    if len(s) == 0:
        return False
    # Too long or too many words -> likely a paragraph
    if len(s) > 80 or len(s.split()) > 8:
        return False
    # Too many punctuation/digits (likely noisy)
    non_alpha = sum(1 for ch in s if not ch.isalpha() and not ch.isspace())
    if non_alpha / (len(s) + 1) > 0.2:
        return False
    # If it contains many stopwords typical of paragraphs, reject
    if len(re.findall(r'\b(and|for|with|that|which|this|are|be|is|to|of|in)\b', s.lower())) >= 3:
        return False
    # If company equals name (or very similar), consider invalid
    name_guess = validate_name('N/A', raw_text)
    if name_guess and s.lower() == name_guess.lower():
        return False
    return True


def _ask_llm_for_company_only(raw_text: str, max_retries=2):
    """
    LLM-only company extractor — use raw_text as-is (no preprocessing).
    Try up to two LLM prompts (primary + stronger fallback). Return company string or None.
    """
    if not client or not raw_text:
        return None

    # --- Primary concise prompt (raw text only) ---
    primary_prompt = (
        "From the text below (raw OCR or manual input), extract ONLY the short formal company/organization name "
        "(one concise phrase, 1-5 words). Do NOT return address, phone, email, or long paragraphs — only a short company name.\n\n"
        "If no clear company is present, respond with N/A.\n\n"
        "Text:\n"
        f"{raw_text}\n\n"
        "Return just the company name or N/A on one line."
    )

    # --- Stronger fallback prompt (more instruction/examples) still using raw_text ---
    fallback_prompt = (
        "You are given raw OCR / contact text. Extract a single, short company/organization name (1-5 words). "
        "Prefer explicit business tokens like 'Pvt', 'Ltd', 'Inc', 'LLC', 'Systems', 'Labs', 'Technologies', 'Solutions', 'Designs', 'Networks'. "
        "If the text contains an email with a domain that looks company-like, you MAY use the domain to name the company. "
        "Do NOT output emails, phones, addresses, or long paragraphs. If no clear company, output N/A.\n\n"
        "Examples:\n"
        "1) 'Ritika\\nDesigner | 9988771100\\nCreovista Designs' -> Creovista Designs\n"
        "2) 'Aniket Yadav\\nCTO - YTech Labs\\naniket@ytech.co' -> YTech Labs\n"
        "3) 'Personal email only: user@gmail.com' -> N/A\n\n"
        "Now extract from this raw text (reply with only the company or N/A):\n\n"
        f"{raw_text}"
    )

    prompts = [primary_prompt, fallback_prompt]

    for idx, prompt in enumerate(prompts[:max_retries]):
        try:
            chat = client.chat.completions.create(
                model="llama-3.1-8b-instant",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=60
            )
            resp = chat.choices[0].message.content.strip()
            # take only first non-empty line
            resp_line = next((ln.strip() for ln in resp.splitlines() if ln.strip()), "")
            # remove labels if accidentally included
            if ':' in resp_line and len(resp_line.split(':',1)[0]) <= 10:
                resp_line = resp_line.split(':',1)[1].strip()
            # normalize basic quotes
            resp_line = re.sub(r'^[\"\']|[\"\']$', '', resp_line).strip()
            if resp_line:
                # Normal LLM might output 'N/A' or similar; return as-is (caller will validate)
                return resp_line
        except Exception as e:
            logger.warning(f"Company-only LLM attempt {idx} failed: {e}")
            time.sleep(0.4 * (idx + 1))

    # If both LLM attempts didn't give a usable single-line answer, return None to let fallback run.
    return None


def extract_with_llm(text, raw_text=None, max_retries=3):
    """
    LLM-first extraction. Try primary LLM parse (JSON or labeled lines).
    If company looks invalid, do a focused LLM pass for company only.
    Only use regex heuristics as a last fallback.
    """
    if not text:
        return {"name": "N/A", "company": "N/A", "description": "N/A", "phone": "N/A", "email": "N/A"}
    raw_text = raw_text or text

    # 1) Primary LLM attempt
    if client:
        prompt = EXTRACTION_PROMPT.format(text=text)
        for attempt in range(max_retries):
            try:
                chat = client.chat.completions.create(
                    model="llama-3.1-8b-instant",
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.02,
                    max_tokens=300
                )
                response = chat.choices[0].message.content.strip()
                parsed = _try_parse_json_or_label_lines(response)
                if parsed:
                    # normalize keys exist
                    parsed = {k: parsed.get(k, 'N/A') for k in ['name', 'company', 'description', 'phone', 'email']}
                    for key in parsed:
                        parsed[key] = clean_markdown(parsed[key]) if isinstance(parsed[key], str) else parsed[key]
                    # validators
                    parsed['name'] = validate_name(parsed.get('name', 'N/A'), raw_text)
                    parsed['company'] = validate_company(parsed.get('company', 'N/A'), raw_text)
                    parsed['description'] = validate_description(parsed.get('description', 'N/A'), raw_text)
                    parsed['phone'] = validate_phone(parsed.get('phone', 'N/A'), raw_text)
                    parsed['email'] = validate_email(parsed.get('email', 'N/A'), raw_text)

                    # If company looks invalid, try a focused LLM pass for company-only
                    if not is_company_valid(parsed.get('company'), raw_text):
                        logger.info("Primary LLM returned invalid company — trying focused company-only LLM pass.")
                        company_only = _ask_llm_for_company_only(raw_text)
                        if company_only:
                            company_only = clean_markdown(company_only)
                            if is_company_valid(company_only, raw_text):
                                parsed['company'] = validate_company(company_only, raw_text)
                    return parsed
                else:
                    # If LLM returned freeform, attempt to extract labeled lines from it
                    # attempt to heuristically find "Description:" or "Company:" in free text
                    parsed_free = _try_parse_json_or_label_lines(response)
                    if parsed_free:
                        # same normalization, then validate company
                        parsed = {k: parsed_free.get(k, 'N/A') for k in ['name', 'company', 'description', 'phone', 'email']}
                        for key in parsed:
                            parsed[key] = clean_markdown(parsed[key]) if isinstance(parsed[key], str) else parsed[key]
                        parsed['company'] = validate_company(parsed.get('company', 'N/A'), raw_text)
                        parsed['description'] = validate_description(parsed.get('description', 'N/A'), raw_text)
                        if not is_company_valid(parsed.get('company'), raw_text):
                            company_only = _ask_llm_for_company_only(raw_text)
                            if company_only and is_company_valid(company_only, raw_text):
                                parsed['company'] = validate_company(company_only, raw_text)
                        return parsed
                # If response not parsed, break to fallback after loop
                logger.warning("LLM response could not be parsed into fields; attempting reload/retry.")
            except Exception as e:
                logger.error(f"LLM error: {e}")
                time.sleep(0.5 + attempt * 0.8)
        logger.warning("LLM attempts exhausted or returned no usable structured output.")
    else:
        logger.warning("No LLM client configured; going to regex fallback.")

    # 2) FALLBACK (regex heuristics) — only reached if LLM fails both primary & focused attempts
    try:
        email = validate_email("N/A", raw_text)
        phone = validate_phone("N/A", raw_text)
        name_candidate = validate_name('N/A', raw_text)
        company_candidate = validate_company('N/A', raw_text)
        description_candidate = validate_description('N/A', raw_text)
        fallback = {
            "name": name_candidate or "N/A",
            "company": company_candidate or "N/A",
            "description": description_candidate or "N/A",
            "phone": phone or "N/A",
            "email": email or "N/A"
        }
        logger.info(f"Fallback extraction result: {fallback}")
        return fallback
    except Exception as ex:
        logger.error(f"Fallback extractor failed: {ex}", exc_info=True)
        return {"name": "N/A", "company": "N/A", "description": "N/A", "phone": "N/A", "email": "N/A"}