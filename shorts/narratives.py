"""Authored original story beats. External references inform the setting only."""

# title, search, mood, factual reference, and four original narration beats
STORIES = {
    "Animals": (
        "The Bat and the Bridge", "bat wildlife animal echolocation night",
        "fictional wildlife vignette",
        "https://www.nps.gov/subjects/bats/index.htm",
        ("Darkness. Then an echo.",
         "A little bat sweeps over a dark river. A bridge fills the sky ahead, and the water below is almost still.",
         "Its calls bounce off the bridge. Listening for their echoes gives the bat clues about the space in front of it.",
         "It slips beneath the arch. To a bat, the darkest stretch of river can still be full of information. This little flight is imagined."),
    ),
    "SciFi": (
        "The Last Sunbeam", "science fiction lunar moon robot short film",
        "clearly labelled science fiction",
        "https://science.nasa.gov/moon/",
        ("One sunbeam left.",
         "On an imagined lunar station, a repair robot carries a seed tray into a dark greenhouse. The light is moving off the floor.",
         "The robot could chase the light, but its wheels would crush the only seedling. Instead, it angles a polished spare panel toward the window.",
         "A tiny leaf brightens. The robot spends the last sunbeam on the plant, then settles down beside it in the dark."),
    ),
    "Oddities": (
        "The Borrowed Shadow", "strange optical shadow mystery curious perspective",
        "fictional optical mystery",
        None,
        ("That shadow moves.",
         "A museum guard sees a painted doorway cast a shadow across the hall. A door should move before its shadow does, but this one is flat.",
         "A delivery cart rolls past the lamp. Its tall handle is doing all the work. The painted doorway just happens to line up with it.",
         "The guard moves the lamp a little. The phantom door vanishes, leaving a perfectly ordinary cart and a much less ordinary story."),
    ),
    "Humor": (
        "The Elevator Button", "funny elevator comedy visual joke sketch",
        "original situational comedy",
        None,
        ("Going up? Sort of.",
         "A person presses the elevator button, waits a beat, and presses it again. The light is already on, but the tapping gets faster.",
         "The elevator doors open behind them. They have been waiting for a car on the other side of the hall without turning around.",
         "They finally step inside. Then they look down and realize the thing they kept tapping was the little light beside the button."),
    ),
    "Technology": (
        "One Byte, Two Stories", "technology data computer binary pixels code",
        "visual technology explainer",
        None,
        ("Same bits. New picture.",
         "A display gets a row of eight bits. The program treats them as a number and writes a value into a box.",
         "Another program receives the same bits. It treats each one as a switch for a tiny light. The value becomes a row of bright and dark dots.",
         "The bits did not change. The rule did. That is why a file format matters before a computer can turn stored bits into a picture."),
    ),
    "Stories": (
        "The Bench With Two Seats", "short story fiction emotional bench kindness",
        "fictional visual story",
        None,
        ("She leaves one seat.",
         "Every evening, a woman puts her bag on the ground beside a park bench. The seat next to her stays empty.",
         "A child carrying a broken paper kite asks if the seat is taken. She shakes her head and pulls a length of string from her bag.",
         "They meet again the next day and fly the repaired kite until lunch. The empty seat had always been the easiest way to leave room for someone."),
    ),
    "Psychology": (
        "The Quiet Red Dot", "psychology attention perception focus visual observation",
        "perception thought experiment",
        None,
        ("Watch the red dot.",
         "Imagine counting the footsteps of a puppet as it crosses a little stage. You may find yourself watching its shoes on every step.",
         "Now replay the same imagined scene, but look at its hand. It has been carrying a red ball the entire time.",
         "The stage hasn't changed. The question has. In this thought experiment, a different task gives you a different place to look."),
    ),
    "Everyday": (
        "The Lid Trick", "everyday life knowledge kitchen steam lid condensation",
        "everyday science",
        None,
        ("Where did water come from?",
         "A clear lid sits above a bowl of warm water. From the side, the lid starts dry, then tiny drops appear underneath it.",
         "Water vapor touches the cooler lid and condenses. The drops meet and grow, until one is large enough to run sideways.",
         "Tilt the lid and the drop changes direction. The water did not come through the lid. The vapor was already in the air above the bowl."),
    ),
    "Science": (
        "A Coin With a Twin", "science physics reflection mirror light experiment",
        "optics explainer",
        None,
        ("One coin. Two images.",
         "Place a coin between two small mirrors so you can see the coin and its reflections. There is still only one coin on the table.",
         "Bring the mirrors closer to facing one another. Reflected light can meet another mirror, and more images can enter your view.",
         "The images are different paths for light from the same coin. Move your head sideways and see which path disappears first."),
    ),
}

DEMO_TOPICS = ("Animals", "SciFi")


def narrative_lesson(topic, ordinal):
    title, _, mood, reference, narration = STORIES[topic]
    if ordinal != 0:
        raise IndexError(ordinal)
    return {
        "id": f"{topic.lower()}-01", "topic": topic, "method_index": 0, "method": title,
        "title": title, "headline": narration[0], "beats": ["OPEN", "SETUP", "TURN", "PAYOFF"],
        "script": list(narration), "summary": f"An original {mood}. {narration[0]}",
        "tags": [topic, mood, "Shorts"], "story_format": mood,
        "reference_urls": [reference] if reference else [],
    }
