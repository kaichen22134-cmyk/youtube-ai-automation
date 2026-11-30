"""Original, offline scripts assembled from authored lessons and examples."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Topic:
    name: str
    query: str
    examples: tuple[str, ...]
    methods: tuple[tuple[str, str, str], ...]


TOPICS = (
    Topic("Focus", "focus productivity shorts", (
        "writing a report", "reviewing a lecture", "planning a trip", "answering email",
    ), (
        ("Remove one distraction", "Put your phone out of reach before you begin.",
         "Work for five minutes and count how often you reach for it."),
        ("Make a landing note", "When an unrelated thought appears, write it on a scrap of paper.",
         "Keep working, then review your note when the timer ends."),
        ("Name the next action", "Write one action you can finish in two minutes.",
         "Do that action and check if the next step is easier to name."),
    )),
    Topic("Learning", "study tips active recall shorts", (
        "learning geography", "studying a new language", "reviewing biology", "practicing history",
    ), (
        ("Recall before rereading", "Close the page and write three facts from memory.",
         "Open the page and check which fact needs another look."),
        ("Make a reverse question", "Turn one fact into a question that starts from its answer.",
         "Try both directions and mark the one that takes more effort."),
        ("Explain with an example", "Pick one idea and invent a concrete example of it.",
         "Check the example against your notes and fix one mismatch."),
    )),
    Topic("Planning", "weekly planning checklist shorts", (
        "finishing a school project", "getting dinner ready", "organizing a meeting", "preparing for a trip",
    ), (
        ("Plan from the finish", "Write what done looks like, then name what must happen just before it.",
         "Repeat once more and put the earliest step on your calendar."),
        ("Find the bottleneck", "List three steps and circle the one waiting on another person.",
         "Send the smallest useful question before you start the other steps."),
        ("Set a stopping rule", "Pick a time limit and write the minimum finished version in one sentence.",
         "Stop at the limit and compare your result with that sentence."),
    )),
    Topic("Writing", "writing editing tips shorts", (
        "writing a class essay", "drafting an email", "preparing a report", "writing a newsletter",
    ), (
        ("Put the action first", "Underline the sentence that tells the reader what to do.",
         "Move it to the top and check whether the opening still makes sense."),
        ("Test a concrete detail", "Circle a vague word and replace it with a specific example.",
         "Read both versions aloud and ask which one is easier to picture."),
        ("Read the transitions", "Read only the first sentence of each paragraph.",
         "If one idea jumps ahead, add the missing link to that paragraph."),
    )),
    Topic("Organization", "desk organization tips shorts", (
        "sorting a desk drawer", "organizing your backpack", "tidying a craft shelf", "clearing a kitchen counter",
    ), (
        ("Move the frequent item", "Pick one thing you use every day and give it the easiest spot to reach.",
         "Put it back there today and check whether that spot actually works."),
        ("Try a temporary tray", "Put uncertain items in a single tray and leave the rest where it belongs.",
         "Tomorrow, look at each item and choose exactly one place for it."),
        ("Name each spot", "Group three related items and give the group one plain name.",
         "Put one item away with your eyes open and check whether the name fits."),
    )),
    Topic("Photography", "phone photography tips shorts", (
        "photographing a plant", "photographing a book", "photographing a mug", "photographing a toy",
    ), (
        ("Move the camera", "Take one picture at eye level, then take one from a lower angle.",
         "Compare the backgrounds and keep the angle with fewer distractions."),
        ("Turn toward the light", "Make one photo with the light behind the object and one with light from the side.",
         "Look at the shadows in both pictures and pick the clearer shape."),
        ("Leave useful space", "Take one centered photo and another with room on one side.",
         "Look at both photos at thumbnail size and check where your eye lands first."),
    )),
)


def lesson_for(topic, ordinal):
    method, action, check = topic.methods[ordinal % len(topic.methods)]
    example = topic.examples[ordinal // len(topic.methods)]
    return {
        "id": f"{topic.name.lower()}-{ordinal + 1:02}",
        "topic": topic.name,
        "title": f"{method} while {example}",
        "script": [
            f"Try one small experiment while {example}. Here is what to change.",
            action,
            check,
            "Write down what you noticed in one sentence. Keep the change only if it helps you.",
        ],
        "tags": [topic.name, "small experiment", "Shorts"],
    }
