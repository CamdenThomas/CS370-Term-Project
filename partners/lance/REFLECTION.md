# REFLECTION — Lance Baron

One page, written at M5.

## Where the agent was most reliable against real hardware

The agent was able to *debug* things with commands very well. At this point I am sure
that there is no purely firmware issue that it could not diagnose, but when the problem
is with real HW it tends to struggle because it cannot see as well. For this project
that was one of the reasons that the hard problems were tackled in SW rather than
implementing more HW, as it would be more costly in terms of budget, and Claude's
weakness with HW.

## Where it was least reliable

> The handout's framing: it will confidently reason about a sensor it has never met,
> and be wrong in ways that only an instrument can catch. Name a specific instance.

There are two concepts that come to mind. The first being Claude acting without feedback
which is something I detail more in episode 6 and the next section, with the second
being something I will call *conceptual borrowing* for design problems, which was also
covered in episode 7. This happened when I was working on the *protocol* for socket text
format, and Claude ran into a wall for figuring out numbers vs text, where it had
planned on hard coding number allowed flags. It seemed obvious that quotes would be a
solution as it is a concept borrowed from programming, but Claude had written off
typemarks as clutter. I think Claude tends to hardcode a lot more than a good
programmer, and this example reinforced that idea. To reiterate I think Claude can get
functional code, but often fails to see the larger situation where borrowing concepts
from other places would make for a better solution.

## One bug it introduced that I caught

> What the bug was, how I caught it, and what changed in my workflow afterward.

The instance that I really thought about was one detailed in Episode 6. It introduced a
minor logic error in the webpage, but it was not able to catch it without human
intervention. It made me really think about *how does it catch its mistakes*, as it has
happened multiple times where it will start to make a response after finishing a task,
then find a mistake, and fix it without input. I settled on the reasoning being
**feedback**. Claude can fix the majority of its mistakes with a strong definition of
correct, and with a way to test against that. If Claude does not have either of those
then it tends to fail, or at the very best case still make minor mistakes. The main
thing for me was always trying to get Claude to have access to feedback, regardless if
it was ssh, access to running testing, or just saying how the test results came back.

## The distance between what I wanted to build and what I built

> The device shipped in Week 15 is smaller than the one imagined in Week 5. A sensor
> was substituted, a feature cut, a claim narrowed. Account for it honestly — that
> accounting is the thing being graded, not the absence of the gap.

Going in I had imagined a custom board solving this problem. Over the summer I had
worked at a PCB design company where that was the norm, and I think I went into this
project biased toward that solution. There are some advantages to a custom board, but it
adds a lot of overhead, not only in terms of fiscal budget, but also in time budget.
This project only had 15 weeks to work while both people working on it are in school
full time. This project did not have infinite time to be worked on.

The biggest thing that I missed was a *sleep* function where it would still be on, just
be ultra low power, and only wake on car start. The software solution ended up being
quite good still, but it was not what I imagined going in. Other than the sleep function
I think things more like a product should be, like a proper enclosure, better UI, etc.
Those would come in the case of a proper product, but I kept on having to de-scope as I
wanted this to be a full product, even though this project was more of a
proof-of-concept.

