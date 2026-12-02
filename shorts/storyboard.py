"""Offline storyboard and contracts for a future local ComfyUI adapter."""

from typing import Protocol, TypedDict


class Subtitle(TypedDict):
    start_seconds: float
    end_seconds: float
    text: str


class Shot(TypedDict):
    number: int
    start_seconds: float
    duration_seconds: float
    prompt: str
    negative_prompt: str
    camera_motion: str
    narration: str
    subtitles: list[Subtitle]


class LocalVideoRenderer(Protocol):
    """An adapter maps a shot to the user's installed ComfyUI workflow nodes."""

    def submit(self, shot: Shot, *, workflow_name: str) -> str: ...
    def status(self, prompt_id: str) -> str: ...


SCENES = {
    "Animals": ("a bat silhouette crosses a moonlit river", "a small bat approaches a stone arch across a river",
                "soft concentric echo graphics reflect from the bridge stone", "the bat clears the arch with the river flowing below"),
    "SciFi": ("the last shaft of sunlight narrows across a lunar greenhouse floor", "a squat robot cradles a seed tray in a dark greenhouse",
              "the robot tilts a silver panel so a warm beam reaches a tiny leaf", "the last glow falls on the seedling beside a resting robot"),
    "Oddities": ("a painted doorway appears to cast a moving shadow", "a museum guard studies a flat painted doorway",
                "a delivery cart handle crosses a small lamp beam", "the guard moves the lamp and reveals the ordinary cart"),
    "Humor": ("an impatient finger taps a tiny elevator light", "a person waits in a silent elevator lobby",
              "elevator doors slide open behind the waiting person", "the person looks back at the light and shakes their head"),
    "Technology": ("eight backlit pixels flicker on and off", "the eight bits appear on a clean numeric display",
                    "a row of lamps lights up in the same pattern", "the two visual interpretations sit next to one another"),
    "Stories": ("one side of a park bench sits empty", "a woman puts her bag beside the bench",
                "a child offers a broken paper kite and receives a piece of string", "a repaired kite draws an arc across a clear sky"),
    "Psychology": ("a small red ball peeks out beside a puppet", "a puppet takes measured steps across a miniature stage",
                   "the view reframes the puppet's hand and reveals the red ball", "the steps and ball appear in the same composition"),
    "Everyday": ("one clear drop grows beneath a lid", "steam rises gently above a bowl of warm water",
                 "tiny beads on the underside of the lid merge", "the lid tilts and a water droplet slides to one side"),
    "Science": ("a coin and its mirror image sit side by side", "two small mirrors converge around a coin",
                "additional reflections emerge between the mirror edges", "a sideways view hides one of the reflected paths"),
}
MOVES = ("quick push-in", "slow lateral tracking shot", "small orbit toward the key detail", "gentle pull-back")
NEGATIVE = "text, subtitles, logos, watermarks, celebrity likeness, copied footage, flicker, warped objects"


def build_storyboard(lesson, scene_ends, captions, total_duration, tempo):
    shots = []
    setup = SCENES.get(lesson["topic"])
    for index, narration in enumerate(lesson["script"]):
        start = scene_ends[index - 1] if index else 0
        end = scene_ends[index]
        motion = MOVES[index]
        action = setup[index] if setup else f"original visual demonstration of {lesson['method'].lower()}: {narration}"
        shots.append({
            "number": index + 1,
            "start_seconds": round(start / tempo, 3),
            "duration_seconds": round((end / tempo if index < len(scene_ends) - 1 else total_duration)
                                      - start / tempo, 3),
            "prompt": f"Vertical 9:16, original cinematic illustration, {action}. {motion}. Consistent subject and lighting.",
            "negative_prompt": NEGATIVE,
            "camera_motion": motion,
            "narration": narration,
            "subtitles": [{"start_seconds": round(left / tempo, 3), "end_seconds": round(right / tempo, 3), "text": words}
                          for left, right, words in captions if start <= left < end],
        })
    return {"schema_version": 1, "backend": "local-comfyui-contract", "model_hint": "Wan 2.2 5B",
            "target": {"width": 1080, "height": 1920, "fps": 24}, "shots": shots}
