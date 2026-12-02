def N(text):
    return {"kind": "narration", "speaker": None, "display_name": None, "action": None, "text": text}

def S(speaker, text, action=None, name=None):
    return {"kind": "speech", "speaker": speaker, "display_name": name, "action": action, "text": text}

def T(speaker, text):
    return {"kind": "thought", "speaker": speaker, "display_name": None, "action": None, "text": text}

def scene(title, location, time, mood, present, clues, *lines):
    return {"title": title, "location": location, "time": time, "mood": mood,
            "present": list(present), "new_clues": list(clues), "lines": list(lines)}
