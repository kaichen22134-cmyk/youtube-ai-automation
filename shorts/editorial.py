"""Original, offline scripts assembled from authored lessons and examples."""

from dataclasses import dataclass

from .narratives import STORIES, narrative_lesson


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
    Topic("Kitchen", "recipe kitchen tips", ("mixing a dressing", "arranging a snack", "preparing a sandwich"), (
        ("Test the texture", "Set out two small samples. Spread one thinly and leave the other in a mound.",
         "Tilt the plates and compare how far each portion moves."),
        ("Build two bites", "Keep the ingredients the same and change the order in one bite.",
         "Take one bite of each and note which ingredient you notice first."),
    )),
    Topic("Nature", "plant nature observations", ("observing a houseplant", "looking at a branch", "checking a garden path"), (
        ("Make a shadow map", "Trace where the light ends without moving the object.",
         "Return later and mark the new edge next to the original line."),
        ("Look at two scales", "Sketch the whole shape, then draw one tiny detail next to it.",
         "Circle a pattern that appears in both sketches."),
    )),
    Topic("Design", "design sketch tips", ("designing a poster", "sketching a menu", "making a cover"), (
        ("Test the silhouette", "Draw two bold thumbnail shapes and hide all the tiny details.",
         "Step back and see which shape reads faster."),
        ("Change the hierarchy", "Make two versions with the same words but a different largest line.",
         "Show them separately and ask which line someone read first."),
    )),
    Topic("Movement", "sports training drills", ("practicing a ball drill", "learning a dance step", "rehearsing a warmup"), (
        ("Mark your rhythm", "Tap the same short pattern twice, first slow and then at your usual speed.",
         "Count whether the last tap lands where you expected."),
        ("Isolate one move", "Practice one small part slowly, then try it inside the whole sequence.",
         "Notice which part changes when you put the move back into context."),
    )),
)


TOPICS += tuple(Topic(name, entry[1], ("original story",), ((entry[0], "", ""),))
                for name, entry in STORIES.items())


def lesson_for(topic, ordinal):
    if topic.name in STORIES:
        return narrative_lesson(topic.name, ordinal)
    method_index = ordinal % len(topic.methods)
    method, action, check = topic.methods[method_index]
    situation = ordinal // len(topic.methods)
    example = topic.examples[situation]
    example_detail = DETAILS[topic.name][situation]
    hook, emphasis, payoff = ANGLES[topic.name][method_index]
    payoff = f"{payoff} {CLOSING_PROMPTS[topic.name]}"
    title_hook = hook.rstrip(".?")
    return {
        "id": f"{topic.name.lower()}-{ordinal + 1:02}",
        "topic": topic.name,
        "method_index": method_index,
        "method": method,
        "title": f"{title_hook} | {method}: {example}",
        "headline": hook,
        "beats": ["THE QUESTION", emphasis.upper(), "COMPARE", "KEEP WHAT WORKS"],
        "script": [hook, f"{example_detail} {action}", check, payoff],
        "summary": f"{hook} Try this while {example}. {action} {check} Share what changed for you.",
        "tags": [topic.name, method, example, "Shorts"],
    }



# Original hooks and takeaway prompts, in the same order as the methods above.
ANGLES = {
    "Focus": (
        ("Phone in reach?", "Move the phone", "Compare the urge with the number of times you actually picked it up."),
        ("Catch that thought.", "Park the thought", "Your note is a place to return to when the task is done."),
        ("Stuck? Start smaller.", "Two minutes", "Save the step that got you moving as your cue for next time."),
    ),
    "Learning": (
        ("Recall three facts.", "Close the page", "Use the missing fact as tomorrow's first practice question."),
        ("Ask it backwards.", "Reverse the prompt", "Start tomorrow with the direction that was harder."),
        ("Invent one example.", "Find the mismatch", "Keep a corrected example next to the idea in your notes."),
    ),
    "Planning": (
        ("Define done first.", "Work backward", "Put a real starting time next to that first step."),
        ("Find the blocker.", "Find the blocker", "Keep a short list of what you can finish while you wait."),
        ("When is enough?", "Set your finish line", "Use the result to decide whether the time limit was realistic."),
    ),
    "Writing": (
        ("Move the action.", "Move the action up", "Ask someone what they would do after reading the first two lines."),
        ("Picture this.", "Swap in one detail", "Keep the detail that creates the clearest picture for your reader."),
        ("Does it jump?", "Read the first lines", "Read the new transition aloud to check how the ideas connect."),
    ),
    "Organization": (
        ("Too far away?", "Give it a home", "If you still leave it elsewhere, notice where it naturally lands."),
        ("Where's its home?", "Try a holding tray", "Give the tray a review time so it does not become a permanent pile."),
        ("Could you find it?", "Label the group", "Ask someone to point to the right spot using only the label."),
    ),
    "Kitchen": (
        ("Will it slide?", "Tilt the plates", "Keep the texture that suits how you want to serve it."),
        ("Swap the layers.", "Change the order", "Use the order that makes the flavor you want easiest to notice."),
    ),
    "Nature": (
        ("Watch that shadow.", "Trace the edge", "Write the two observation times beside your lines."),
        ("Look much closer.", "Draw the detail", "Use the two drawings to show someone the pattern you spotted."),
    ),
    "Design": (
        ("Hide the details.", "Compare the shapes", "Develop the thumbnail you can still recognize from far away."),
        ("What reads first?", "Swap the emphasis", "Make the first line support what your reader needs to know."),
    ),
    "Movement": (
        ("Hear that rhythm?", "Mark the beat", "Slow down until the last beat lands consistently."),
        ("Split the move.", "Practice one piece", "Repeat the short part before trying the full sequence again."),
    ),
    "Photography": (
        ("Try two angles.", "Move the camera", "Save both frames side by side so you can see what moved behind the subject."),
        ("Turn the light.", "Compare the shadows", "Look closely at the edges to see where the shape separates from the background."),
        ("Where'd you look?", "Leave some room", "Try the crop both ways before deciding which space belongs in the frame."),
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
    "Kitchen": ("Mix a small spoonful of dressing.", "Split a small snack into two portions.",
                "Set aside ingredients for two small sandwich bites."),
    "Nature": ("Pick a leaf near a window.", "Look at a branch from a spot you can return to.",
               "Choose one patch of the path to observe."),
    "Design": ("Start with the main message of your poster.", "Choose three items from your menu.",
               "Pick a title and one simple shape for your cover."),
    "Movement": ("Choose a simple pattern you can do comfortably.", "Choose one short part of a dance.",
                 "Pick a low effort motion from your usual warmup."),
    "Photography": (
        "Put a houseplant beside a bright window.",
        "Set a closed book upright on a table.",
        "Set a mug where you can see its handle.",
        "Find a small toy with a recognizable silhouette.",
    ),
}


# Make the final beat an actionable next step, with time to absorb the result.
CLOSING_PROMPTS = {
    "Focus": "Pick one distraction to change before your next session.",
    "Learning": "Put one practice question where you will see it.",
    "Planning": "Write down which step you will start tomorrow.",
    "Writing": "Keep both drafts so the change is easy to see.",
    "Organization": "Try the same spot again before moving anything else.",
    "Photography": "Compare the two frames at the same thumbnail size.",
    "Kitchen": "Use a fresh spoon for each taste as you compare.",
    "Nature": "Write down one detail you did not expect to see.",
    "Design": "Check the result at the size someone will actually see.",
    "Movement": "Repeat once at a pace you can control comfortably.",
}
