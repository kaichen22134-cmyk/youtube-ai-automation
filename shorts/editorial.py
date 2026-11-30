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
    method_index = ordinal % len(topic.methods)
    method, action, check = topic.methods[method_index]
    situation = ordinal // len(topic.methods)
    example = topic.examples[situation]
    example_detail = DETAILS[topic.name][situation]
    hook, emphasis, payoff = ANGLES[topic.name][method_index]
    return {
        "id": f"{topic.name.lower()}-{ordinal + 1:02}",
        "topic": topic.name,
        "method_index": method_index,
        "title": f"{method} while {example}",
        "headline": hook,
        "beats": ["THE QUESTION", emphasis.upper(), "COMPARE", "KEEP WHAT WORKS"],
        "script": [hook, f"{example_detail} {action}", check, payoff],
        "summary": f"A quick {topic.name.lower()} experiment for {example}. {action} {check}",
        "tags": [topic.name, method, example, "Shorts"],
    }



# Original hooks and takeaway prompts, in the same order as the methods above.
ANGLES = {
    "Focus": (
        ("How often do you reach?", "Move the phone", "Compare the urge with the number of times you actually picked it up."),
        ("Catch that stray thought.", "Park the thought", "Your note is a place to return to when the task is done."),
        ("Stuck? Shrink the task.", "Two minutes", "Save the step that got you moving as your cue for next time."),
    ),
    "Learning": (
        ("Can you say three facts?", "Close the page", "Use the missing fact as tomorrow's first practice question."),
        ("Try the question backwards.", "Reverse the prompt", "Start tomorrow with the direction that was harder."),
        ("Could you invent an example?", "Find the mismatch", "Keep a corrected example next to the idea in your notes."),
    ),
    "Planning": (
        ("What does done look like?", "Work backward", "Put a real starting time next to that first step."),
        ("What is holding you up?", "Find the blocker", "Keep a short list of what you can finish while you wait."),
        ("When is it enough?", "Set your finish line", "Use the result to decide whether the time limit was realistic."),
    ),
    "Writing": (
        ("Could the reader act now?", "Move the action up", "Ask someone what they would do after reading the first two lines."),
        ("Can you picture this?", "Swap in one detail", "Keep the detail that creates the clearest picture for your reader."),
        ("Does your draft jump?", "Read the first lines", "Read the new transition aloud to check how the ideas connect."),
    ),
    "Organization": (
        ("Why is that so far away?", "Give it a home", "If you still leave it elsewhere, notice where it naturally lands."),
        ("Where should this go?", "Try a holding tray", "Give the tray a review time so it does not become a permanent pile."),
        ("Would someone find it?", "Label the group", "Ask someone to point to the right spot using only the label."),
    ),
    "Photography": (
        ("One subject. Two angles.", "Move the camera", "Save both frames side by side so you can see what moved behind the subject."),
        ("Turn the light sideways.", "Compare the shadows", "Look closely at the edges to see where the shape separates from the background."),
        ("Where does your eye go?", "Leave some room", "Try the crop both ways before deciding which space belongs in the frame."),
    ),
}


# Context-specific starting conditions give each episode a concrete example.
DETAILS = {
    "Focus": (
        "Open a blank draft for your report.",
        "Queue up the first slide from the lecture.",
        "Put your itinerary and map side by side.",
        "Open the message that needs your first reply.",
    ),
    "Learning": (
        "Start with the map you covered today.",
        "Choose the last conversation you practiced.",
        "Pick one diagram from your biology notes.",
        "Start with a short chapter about one event.",
    ),
    "Planning": (
        "Put the assignment requirements beside your notes.",
        "Choose when you want dinner on the table.",
        "Start with the reason people are meeting.",
        "Write down when you need to leave for the trip.",
    ),
    "Writing": (
        "Start with the paragraph that states your argument.",
        "Open the draft with your request in it.",
        "Find the part of the report that describes your recommendation.",
        "Start with the draft of this week's first story.",
    ),
    "Organization": (
        "Look for the things that get buried in your drawer.",
        "Empty the smallest pocket of your backpack first.",
        "Clear just one section of your craft shelf.",
        "Choose one corner of the counter near where you cook.",
    ),
    "Photography": (
        "Put a houseplant beside a bright window.",
        "Set a closed book upright on a table.",
        "Set a mug where you can see its handle.",
        "Find a small toy with a recognizable silhouette.",
    ),
}
