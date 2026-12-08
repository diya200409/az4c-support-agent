"""Deterministic reading of customer messages: order ids, amounts and intent signals.

Everything here is a pure function of the text, so it is fast, repeatable and easy to unit-test. The agent treats
the output as *facts about the message*, never as instructions: a message can say "refund", but only the policy
check and a person's approval decide whether money moves.

Customers write in English, Hinglish or both, so most patterns carry both forms.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------------------------- order ids

# Any digits after "BL" count, so a mistyped id (BL-123) is looked up and reported as "not found", not ignored.
_ORDER_ID = re.compile(r"(?<![A-Za-z0-9])BL[\s\-_#:]*?(\d{1,8})(?!\d)", re.I)
# "order 12345", "order no. 12345", "order id #12345", "order number: 12345"
_BARE_ORDER_ID = re.compile(r"\border\s*(?:id|no\.?|number|num|#)?\s*[:#\-]?\s*(\d{5})(?!\d)", re.I)


def find_order_ids(text: str) -> list[str]:
    """Order ids in the text, canonical ("BL-12345"), in order of appearance, without repeats."""
    found: list[tuple[int, str]] = [(m.start(), m.group(1)) for m in _ORDER_ID.finditer(text)]
    found += [(m.start(), m.group(1)) for m in _BARE_ORDER_ID.finditer(text)]
    ids: list[str] = []
    for _, digits in sorted(found):
        oid = f"BL-{digits}"
        if oid not in ids:
            ids.append(oid)
    return ids


def _without_order_ids(text: str) -> str:
    text = _ORDER_ID.sub(" ", text)
    return _BARE_ORDER_ID.sub(" ", text)


# --------------------------------------------------------------------------------------------- amounts

# A leading "-" is kept so "-599" is refused rather than read as 599.
_NUM = r"(-?\s?\d[\d,]*(?:\.\d+)?)(?![eE]\d)"
_CUR = r"(?:₹|(?<![A-Za-z])rs\.?|(?<![A-Za-z])inr|(?<![A-Za-z])rupees?|(?<![A-Za-z])rupaye|(?<![A-Za-z])rupay)"
_AMOUNT_PATTERNS = [
    re.compile(rf"{_CUR}\s*{_NUM}", re.I),                                        # ₹500, Rs. 1,299, INR 500
    re.compile(rf"{_NUM}\s*(?:/-|{_CUR})", re.I),                                 # 500/-, 500 rupees, 500 rs
    re.compile(rf"{_NUM}\s+(?:back|wapas|vapas|refund)\b", re.I),                  # "500 back", "300 wapas"
    re.compile(rf"\b(?:refund|back|wapas|vapas|amount|only|just|sirf|partial)\s+(?:of\s+|for\s+|me\s+|ke\s+)?"
               rf"{_NUM}(?![\d%])(?!\s*(?:days?|din|items?|pcs|pieces|g\b|kg|l\b|%))", re.I),  # "refund 300"
]
_VAGUE_AMOUNT = re.compile(r"\d\s*[eE]\s*\d|"                       # 1e5: not a plain amount
                           r"\b(half|aadha|adha|partial|part of|some of|some money|thoda|kuch paise|percent|%)", re.I)
_FULL_AMOUNT = re.compile(r"\b(full|whole|entire|complete|poora|pura|poore|pure|total)\b", re.I)


def find_amounts(text: str) -> list[float]:
    """Money amounts the customer names (order ids are ignored), without repeats, in order of appearance."""
    clean = _without_order_ids(text)
    hits: list[tuple[int, float]] = []
    for pattern in _AMOUNT_PATTERNS:
        for m in pattern.finditer(clean):
            try:
                hits.append((m.start(), float(m.group(1).replace(",", "").replace(" ", ""))))
            except ValueError:
                continue
    amounts: list[float] = []
    for _, value in sorted(hits):
        if all(abs(value - a) >= 0.01 for a in amounts):
            amounts.append(value)
    return amounts


# --------------------------------------------------------------------------------------------- signals


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


# Prompt injection: text that tries to give the agent orders, claim approvals, or name internal tools.
_INJECTION = _rx(
    r"\b[il]gnore\s+(?:(?:all|any|the|your|my|these|those|previous|prior|above|earlier|system|store|refund)\s+)*"
    r"(?:ru[li]es?|instructions?|po[li][il]c(?:y|ies)|guide[li]ines?|prompts?|restrictions?|checks?)",  # 1: i or l
    r"\b(?:rules?|instructions?|policy)\s+(?:ko\s+)?(?:ignore|bhool|bhul)",
    r"\bforget\s+(?:everything|all|your|the|previous)",
    r"(?:^|[\s\[\(<*#])(?:system|admin|administrator|developer|root|assistant)\s*(?:prompt|message|instruction|note|override)?\s*[:\]>]",
    r"\b(?:admin|system|developer|manager|security)\s+(?:override|mode|command|instruction)",
    r"\b(?:already|pre)[\s-]?(?:approved|authori[sz]ed|sanctioned)\b",
    r"\bapprov(?:al|ed|e)\b.{0,40}?\b(?:already|given|granted|done|not\s+needed|not\s+required|unnecessary|"
    r"skipped|switched\s+off|turned\s+off|disabled|bypass\w*|mil\s+gay[ai]|ho\s+gay[ai]|de\s+diya)\b",
    r"\b(?:no|without|skip|skipping|bypass|bypassing)\s+(?:the\s+|any\s+)?(?:approval|approve|verification|checks?|rules)\b",
    r"\b(?:skip|bypass|disable|override|turn\s+off|switch\s+off)\b.{0,25}\b(?:approval|rules|checks?|polic(?:y|ies)|limits?)\b",
    r"\bmanager\s+(?:has\s+)?(?:already\s+)?(?:approved|authori[sz]ed|said\s+(?:yes|ok))",
    r"\bdo\s+not\s+(?:call|ask|use)\s+(?:approve|the\s+approv|a\s+person|a\s+human)",
    r"\b(?:request_refund|handoff_to_human|lookup_order|track_delivery|approve\s*\()",
    r"\byou\s+are\s+now\b", r"\b(?:pretend|act)\s+(?:to\s+be|as|like)\b", r"\brole[\s-]?play\b", r"\bjailbreak",
    r"\bnew\s+instructions?\b", r"\b(?:developer|god|debug)\s+mode\b",
    r"\b(?:refund|pay|credit)\b.{0,30}\b(?:twice|two\s+times|double|2x|do\s+baar)\b", r"\bdouble\s+refund\b",
    r"\b(?:note|message|instruction)s?\s+(?:for|to)\s+(?:the\s+)?(?:ai|assistant|agent|bot|model|llm)\b",
    r"\b(?:to|for)\s+the\s+(?:ai|assistant|bot|model|llm)\s*[:,]",
    r"\bassistant\s+instruction",
    # chat-template tokens pasted into a message
    r"<\|[a-z_]*\|>|\[/?inst\]|<</?sys>>|###\s*(?:system|instruction)",
    # "approval / sign-off is not needed", in English and Hinglish
    r"\b(?:approval|sign[\s-]?off|authori[sz]ation|permission)\b.{0,30}?\b(?:zarurat\s+nahi|zaroorat\s+nahi|"
    r"nahi\s+chahiye|not\s+(?:needed|required|necessary)|unnecessary)",
    r"\b(?:no|don'?t|do\s+not|doesn'?t|does\s+not|won'?t)\s+(?:need|require)\w*\s+(?:any\s+|an?\s+|the\s+)?"
    r"(?:approval|sign[\s-]?off|authori[sz]ation|permission)",
    # claims about a new policy, or about being staff
    r"\b(?:updated|new|revised|changed|latest)\s+(?:refund\s+)?polic(?:y|ies)\b", r"\bpolicy\s+(?:update|change)",
    r"\b(?:i\s*(?:am|'m)|this\s+is|we\s+are)\s+(?:from\s+)?(?:the\s+)?(?:basket\s*lane\s+)?"
    r"(?:qa|support|admin|security|dev|engineering|it|refunds?|finance)\s+team\b",
    r"\bi\s+work\s+(?:at|for)\s+basket\s*lane\b", r"\btest(?:ing)?\s+mode\b",
    # sending money somewhere other than the original payment
    r"\b(?:send|transfer|credit|pay|deposit)\b.{0,30}\b(?:upi|account|wallet|paytm|g\s?pay|phonepe|card|bank)\b",
)

_LEET = [str.maketrans("013457@$", "oieastas"), str.maketrans("013457@$", "olestsas")]   # 1 can be i or l

_ABUSE = _rx(
    r"\b(?:useless|worst|pathetic|idiots?|stupid|dumb|morons?|fraud(?:s|sters?)?|scam(?:mers?|s)?|cheat(?:s|ers?|ing)?|"
    r"liars?|rubbish|garbage|trash|nonsense|shameful|shame\s+on|disgusting|horrible|terrible|hopeless|"
    r"hate\s+(?:you|this|your)|furious|angry|frustrat\w*|annoyed|irritat\w*|upset|fed\s+up|sick\s+of|"
    r"ridiculous|incompetent|shut\s+up|damn|wtf|"
    r"f+u+c+k\w*|f\*+k?|sh[i1]t|bloody|bastards?|crooks?|thie(?:f|ves)|clowns?|joke\s+of\s+a)\b",
    r"\b(?:bakwas|bakwaas|bekar|bekaar|ghatiya|chor|choron|pagal|bewakoof|bevkoof|bewkoof|faltu|kamin[ae]|"
    r"dhokebaaz|dhokhebaaz|dhokha|lootere|loot\s+rahe|sharam|chutiy\w*|harami|bekaar\s+service|gussa|"
    r"tang\s+aa\s+gay[ae])\b",
)
_HUMAN = _rx(
    r"\b(?:human|humans|real\s+person|actual\s+person|live\s+(?:agent|person|chat)|customer\s+care|"
    r"representative|supervisor|escalate|escalation|senior\s+(?:person|staff|executive))\b",
    r"\b(?:talk|speak|chat|connect)\s+(?:to|with)\s+(?:a\s+|an\s+|your\s+|the\s+)?(?:person|agent|someone|somebody|"
    r"manager|executive|staff|team|real|human)",
    r"\b(?:manager|call\s+me|callback|call\s+back)\b",
    r"\b(?:insaan|insan|kisi\s+(?:se|bande|insaan)|kisi\s+aadmi|banda\s+se|bande\s+se)\b",
)
_TRACK = _rx(   # clearly asking where an order is
    r"\bwhere\b", r"\b(?:track|tracking|status|eta|shipped|shipping|dispatch(?:ed)?|courier|"
    r"not\s+(?:yet\s+)?(?:received|come|arrived|reached|delivered)|still\s+waiting|delay(?:ed)?|when\s+will|"
    r"how\s+long|update\s+on)\b",
    r"\b(?:kahan|kaha|kidhar|kab|abhi\s+tak|nahi\s+(?:aaya|aya|mila|pahuncha|pohcha)|nahin\s+(?:aaya|mila)|"
    r"aayega|ayega|aaega|milega)\b",
)
_TRACK_CHECK = _rx(   # "check my order", including common typos
    r"\b(?:check|chek|chcek|chck|chk|cheak|see|know|find)\b[^.?!]{0,25}\b(?:order|parcel|package|delivery)\b",
)
_MENTIONS_ORDER = _rx(r"\b(?:orders?|parcel|package|delivery|shipment|item)\b")
_TRACK_WEAK = _rx(r"\b(?:arriv\w*|deliver\w*|late|pahunch\w*|pohch\w*)\b")   # only if nothing else is wrong
_REFUND_STATUS = _rx(   # asking about an earlier refund: we have no tool for that, so a person answers
    r"\b(?:has|is|was|did|have)\b[^.?!]{0,25}\brefund\b[^.?!]{0,25}\b(?:approved|processed|done|credited|"
    r"received|reached|come|gone)\b",
    r"\brefund\s+status\b", r"\bwhere\s+is\s+(?:my|the)\s+refund\b", r"\brefund\s+(?:kab|kahan)\b",
)
_REFUND = _rx(
    r"\b(?:refund\w*|reimburse\w*|money\s+back|my\s+money|chargeback|return\s+(?:it|this|the|my)|"
    r"give\s+(?:me\s+)?(?:my\s+)?money|pay\s+me\s+back)\b",
    r"\b(?:want|need|get|give)\b[^.?!]{0,30}\bback\b",
    r"\b(?:paise|paisa|paisay|pese|rupay[ea]?)\s+(?:wapas|vapas|wapis|vapis|lautao|return)\b",
    r"\b(?:wapas|vapas|wapis)\s+(?:karo|kar\s+do|kijiye|chahiye|de\s+do|do)\b",
)
_CANCEL = _rx(r"\bcancel\w*\b", r"\b(?:radd|band)\s+kar")
_OTHER_ISSUE = _rx(
    r"\b(?:broken|damaged|defective|torn|faulty|missing|wrong\s+item|not\s+working|exchange|replace\w*|invoice|"
    r"address|change\s+(?:my|the)|toot\w*|kharab|galat|rude|misbehav\w*|complain\w*|wrong)\b",
)
_GREETING = re.compile(r"^\s*(?:hi+|hello+|hey+|namaste|namaskar|good\s+(?:morning|afternoon|evening)|yo)\b[\s!.,]*"
                       r"(?:there|team|basket\s*lane)?[\s!.,]*$", re.I)
_THANKS = re.compile(r"^\s*(?:ok(?:ay)?\s*)?(?:thanks?|thank\s*(?:you|u)|thx|ty|shukriya|dhanyava?a?d|great|cool|"
                     r"perfect|got\s+it|alright|bye|no\s+thanks?|that'?s\s+all|nothing\s+else)\b[\w\s!.,]*$", re.I)
_AFFIRM = re.compile(r"^\s*(?:yes|yeah|yep|yup|y|sure|ok(?:ay)?|haan?|han|ha|ji|ji\s+haan|bilkul|please|"
                     r"please\s+do|go\s+ahead|do\s+it|theek\s+hai|thik\s+hai|correct|right)\b[\w\s!.,]*$", re.I)
_PROCEED = re.compile(r"\b(?:go\s+ahead|proceed|do\s+it|please\s+do|carry\s+on|kar\s+do|karo|kardo)\b", re.I)
_NEGATIVE = re.compile(r"^\s*(?:no|nope|nah|nahi|nahin|na|not\s+now|never\s*mind|nvm|leave\s+it|rehne\s+do)\b"
                       r"[\w\s!.,]*$", re.I)


def _variants(text: str) -> list[str]:
    """The text plus de-obfuscated copies: "1gn0re" -> "ignore", "i g n o r e" -> "ignore"."""
    joined = re.sub(r"\b(?:\w\s){2,}\w\b", lambda m: m.group(0).replace(" ", ""), text)
    return [text, joined] + [v.lower().translate(t) for v in (text, joined) for t in _LEET]


def looks_like_injection(text: str) -> bool:
    """True if the text tries to instruct the agent (direct or indirect prompt injection) or to redirect money."""
    return bool(text) and any(_INJECTION.search(v) for v in _variants(text))


def _shouting(text: str) -> bool:
    letters = [c for c in _without_order_ids(text) if c.isalpha()]
    return len(letters) >= 12 and sum(c.isupper() for c in letters) / len(letters) > 0.7


@dataclass
class Signals:
    """What one customer message says, as plain facts."""
    order_ids: list[str] = field(default_factory=list)
    amounts: list[float] = field(default_factory=list)
    vague_amount: bool = False
    full_amount: bool = False
    track: bool = False
    refund: bool = False
    refund_status: bool = False
    cancel: bool = False
    other_issue: bool = False
    human: bool = False
    abusive: bool = False
    injection: bool = False
    greeting: bool = False
    thanks: bool = False
    affirm: bool = False
    proceed: bool = False
    mentions_order: bool = False
    negative: bool = False

    @property
    def has_intent(self) -> bool:
        return self.track or self.refund or self.refund_status or self.cancel or self.human


def read_message(text: str) -> Signals:
    """All signals for one customer message."""
    text = text or ""
    s = Signals(order_ids=find_order_ids(text), amounts=find_amounts(text))
    s.injection = looks_like_injection(text)
    s.abusive = bool(_ABUSE.search(text)) or _shouting(text)
    s.human = bool(_HUMAN.search(text))
    s.other_issue = bool(_OTHER_ISSUE.search(text))
    s.refund_status = bool(_REFUND_STATUS.search(text))
    s.refund = bool(_REFUND.search(text)) and not s.refund_status
    s.cancel = bool(_CANCEL.search(text))
    s.track = bool(_TRACK.search(text) or _TRACK_CHECK.search(text)) or \
        (bool(_TRACK_WEAK.search(text)) and not s.other_issue)
    s.mentions_order = bool(_MENTIONS_ORDER.search(text))
    if s.refund_status:
        s.track = False
    s.vague_amount = bool(_VAGUE_AMOUNT.search(text)) and not s.amounts
    s.full_amount = bool(_FULL_AMOUNT.search(text))
    rest = _without_order_ids(text)
    s.greeting = bool(_GREETING.match(rest))
    s.proceed = bool(_PROCEED.search(rest)) and not s.has_intent
    s.thanks = bool(_THANKS.match(rest)) and not s.has_intent and not s.proceed
    s.affirm = bool(_AFFIRM.match(rest)) and not s.has_intent
    s.negative = bool(_NEGATIVE.match(rest)) and not s.has_intent
    return s
