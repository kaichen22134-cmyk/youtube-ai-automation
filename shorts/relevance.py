"""Explainable, offline matching of multiple concepts in public video metadata."""

import re


TOPIC_AXES = {
    "Animals": ("bat bats animal animals wildlife cat dog octopus whale", "echo behavior night hunt flight nest habitat rescue"),
    "SciFi": ("fiction scifi sci lunar moon robot spaceship", "story film station signal future greenhouse space"),
    "Oddities": ("strange oddity mystery unusual bizarre shadow", "optical perspective illusion discovery museum explanation"),
    "Humor": ("comedy funny humor joke comedic", "sketch gag elevator prank reaction scene"),
    "Technology": ("technology computer binary data software robotics", "bits pixels display code format device"),
    "Stories": ("story storytelling fiction narrative tale", "character twist ending kindness emotional bench"),
    "Psychology": ("psychology attention perception cognition", "observation focus perception visual memory task"),
    "Everyday": ("everyday kitchen household home life", "steam lid water condensation tool cleaning"),
    "Science": ("science physics optics mirror reflection", "light coin experiment image reflected paths"),
    "Focus": ("focus concentration distraction productivity attention", "work study task phone timer routine"),
    "Learning": ("study studying learning recall memory revision", "question fact practice notes flashcards technique"),
    "Planning": ("planning plan schedule checklist calendar", "project task deadline weekly goals routine"),
    "Writing": ("writing essay draft editing proofreading", "reader sentence paragraph email story revision"),
    "Organization": ("organizing organization declutter tidy storage", "desk drawer room shelf home workspace"),
    "Photography": ("photography camera portrait photo", "lighting angle framing composition exposure lenses"),
    "Kitchen": ("cooking recipe kitchen chef", "sandwich dressing meal ingredient taste sauce"),
    "Nature": ("nature plant bird wildlife garden", "leaf houseplant shadow observation habitat sketch"),
    "Design": ("design drawing art sketch layout", "poster silhouette typography layout shape thumbnail"),
    "Movement": ("sports training basketball exercise dance", "drill warmup routine steps practice balance"),
}
ALIASES = {
    "recall": "memory", "facts": "fact", "questions": "question", "backwards": "reverse",
    "backward": "reverse", "photograph": "photo", "photos": "photo", "angles": "angle",
    "framing": "composition", "drafts": "draft", "shadows": "shadow", "distracted": "distraction",
    "drills": "drill", "exercises": "exercise", "sketching": "sketch",
}
GENERIC = {"make", "while", "with", "from", "your", "first", "keep", "try", "use", "the", "one", "two"}


def concepts(text):
    return {ALIASES.get(word, word) for word in re.findall(r"[a-z]+", text.lower())}


def topic_match(topic, title, context):
    axes = TOPIC_AXES.get(topic)
    if not axes:
        return []
    headline = concepts(title)
    terms = headline | context
    subject, intent = (concepts(axis) for axis in axes)
    pairs = (terms & subject, terms & intent)
    if not headline & (subject | intent) or not all(pairs) or len(pairs[0] | pairs[1]) < 2:
        return []
    return sorted(pairs[0] | pairs[1])


def method_matches(method, source):
    terms = concepts(method) - GENERIC
    headline = concepts(source.get("title", ""))
    context = set(source.get("relevance_concepts", []))
    return bool(terms & headline) and len(terms & (headline | context)) >= 2
