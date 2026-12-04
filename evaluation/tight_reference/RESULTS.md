# Tight reference outlines: first results

Drawn by machine with `draw.py` on 21 November 2026 in two ways, Segment Anything (the default) and GrabCut,
every outline checked by eye at full size, refined on 22 November (below), and scored with
`compare.py --review review.json`. None has been approved by the mentor yet.

## What was drawn

24 photos, 69 people. Segment Anything redrew 67; GrabCut redrew 65. Where a drawing strayed too far from the
person, COCO's outline was kept.

Checked side by side, **Segment Anything is as good as or tighter than GrabCut for every person kept as a
reference**. GrabCut leaked into the background in about ten places (ground below the feet, a strip of wall, a
dune, a skateboard); Segment Anything did not. GrabCut's first version also lost thin limbs on carpet and
grass until its "certainly the person" core was given each limb's middle line.

After the check, **45 people are kept as references** (`review.json`): 17 from the mentor's own example
sheet, 9 partly hidden, 7 single, 7 close pairs and 5 in crowds. 24 are left out with their reasons
(README.md). One of them, a dark figure against a dark wall, was first kept and then taken out on a closer
look: the drawing misses both bent arms.

## Refining the drawings (22 November)

Two refinements were tried on all 69 people, and each changed outline was compared with the old one by eye,
zoomed in on the place where they differ most.

- **Kept: a second Segment Anything pass.** The second pass is given the first pass's answer as a hint. It
  moved 26 people. Of the 15 references among them it made 11 better, removing spikes into the gap between
  legs, detours into a neighbour's shorts, small spurs into a hand, a held racket and a plate on a lap. It
  left 2 about the same and made 2 worse: it cut off a catcher's mitt and took in a phone held in front of
  the body. Those two people keep the single pass (`ONE_PASS` in `draw.py`). Two of the improved references
  had defects the first check missed: a chunk of dark background beside a neighbour's hand (524602) and a
  jagged detour near a bracelet (521435).
- **Dropped: COCO's limb keypoints as extra points on the person.** They did not fix the three bad drawings
  (the dark figure's elbow and wrist points were already inside his drawing; the chair piece grew), and in
  busy scenes they pulled in a neighbour's hand and lost a leg.
- **Dropped: a finer outline (0.5 px instead of 1 px of simplification).** It moved no outline by more than
  1 px, the smallest step the distance measure registers, and made the files 2.4 times larger.

The verdicts in `review.json` are unchanged: the 15 references that moved were checked again. The 24 people
left out stay out; their reasons are about the photo (a fence, a dugout, night, hidden pieces), and the three
bad drawings did not improve. The figures below are from the refined references.

## How closely the references follow edges in the photo

The "on the boundary" share from `backend/app/services/boundary_fit.py`, for the 45 references:

| Kind of photo | People | COCO (median) | Segment Anything (median) | GrabCut (median) |
|---|---|---|---|---|
| one person | 7 | 89.3% | 95.9% | 98.0% |
| two people close together | 7 | 83.8% | 95.3% | 98.1% |
| partly hidden | 9 | 86.5% | 96.5% | 97.8% |
| crowd | 5 | 87.8% | 98.6% | 99.5% |
| the mentor's example sheet | 17 | 82.8% | 92.2% | 93.6% |

GrabCut medians are from its own review, with 47 people kept.

## Why this cannot set the pass mark

- **The measure prefers the method that snaps to colour edges, not the tighter outline.** GrabCut cuts along
  colour edges, so it scores higher; Segment Anything traces a smooth line that can sit a pixel or two off
  the strongest edge, so it scores lower although it looked tighter by eye.
- **The marks the references suggest disagree with the mentor.** With Segment Anything references, the mark
  that 95% of them meet is 84%, which 24 of the same 45 people's COCO outlines (53%) would also pass. With
  GrabCut references it was 86%. Both are below the 87.2–87.5% scored by three outlines the mentor rejected.
- **The provisional 90% mark rejects tight outlines.** It passes only 35 of the 45 Segment Anything
  references. The lowest are people pressed together on the mentor's photos (76.2% to 86.2%) and one of a
  close pair (83.3%): hair and touching neighbours give weak edges.

So the share of an outline lying on photo edges works in open scenes but cannot be the tightness judge in
crowded or dim photos. The better comparison, which the research supports, is to measure each annotation
against a high-quality reference mask of the same person, such as these Segment Anything outlines, with a
boundary measure and a tolerance band.

## What is not shown

- **That the mentor agrees these are tight.** He should review some, starting with the 17 from his own sheet.
- **That a person drawing by hand reaches the same result.** Machine outlines can be tighter than hand drawing.
- **People who are small, blurred, behind a fence or in the dark.** They are left out of the references.

## Distance from the reference agrees with the mentor on all 17 people it can check

`distances.py` compares each of COCO's outlines with the person's reference, boundary to boundary, using
`backend/app/services/boundary_distance.py`. "Outward" is how far the outline reaches beyond the person;
"inward" is how far the person reaches beyond the outline. The figure is the distance that 95% of the
boundary stays within. 17 of the 21 outlines the mentor judged have a kept reference:

| Person | Mentor | Outward | Inward | Mask IoU | Boundary IoU at 1% of the diagonal |
|---|---|---|---|---|---|
| fire performer (1236789) | tight | 3.0 px | 0.0 px | 0.910 | 0.687 |
| bride (431398) | tight | 3.0 px | 1.0 px | 0.964 | 0.739 |
| 14 others he rejected | not tight | 4.2–23.1 px | 1.0–13.0 px | 0.786–0.920 | 0.306–0.632 |
| white-haired man (2198581) | not tight | 7.2 px | 1.0 px | 0.947 | 0.529 |

- **The mentor's two tight outlines lie closer to their references than all 15 he rejected.** This holds
  for the 80th, 90th, 95th and 98th percentile of the distance, and for Boundary IoU at 0.5%, 0.75%, 1% and
  2% of the diagonal. A random order would put both first about once in 136 tries.
- **Area overlap cannot do this.** The white-haired man's outline, which takes in the head in front of him,
  has a higher mask IoU (0.947) than the fire performer's (0.910). The distance shows where it goes wrong:
  7.2 px outward, but only 1.0 px inward.
- **The tolerance the tight outlines need is 0.39% of the photo's diagonal**, about 3.1 px on a 640x480
  photo; both tight outlines lie 3.0 px from their references. The closest rejected outline is at 0.53%
  (4.2 px), so the gap is about 1.2 px. Before the refinement it was 0.47% against 0.56%, under 1 px; the
  bride's reference was the one that moved. A gap this small, from two examples, is still too thin to finalise.
- **At that tolerance 27 of the other 28 COCO outlines fail**, which matches the mentor's view that COCO's
  outlines are generally not tight. The one that passes, a batter, looks as close as the bride's by eye; the
  mentor has not judged it.

- **It also says where.** The places farther from the reference than the tolerance come out as `extra` and
  `missing` regions in the review screen's format. On the white-haired man they mark the strip over the head
  in front of him, his shoulder and the loose top of his head; on a player, the grass between his legs; on
  the woman in uniform, a neighbour's hand and phone taken in (`extra`) and her right arm left out
  (`missing`). On the bride there are none.

So a boundary distance against a checked reference reproduces the mentor's verdicts where mask IoU does not,
and it names the side that is wrong. The edge-share measure also ranks his sheet correctly, but it rejected
tight references in crowded and dim photos because it needs strong edges in the photo; this measure needs a
good reference instead, so it can only be as right as the reference. The pass mark still needs more judged
outlines: the research report suggests about 40 more, plus a second careful redraw of the tight ones to
see how far two careful outlines differ.

## Segment Anything disagreeing with itself does not show which references to distrust

The research suggested treating a reference as uncertain when Segment Anything draws a different outline for
slightly different prompts. `agreement.py` drew all 69 people again with four other prompts (the box alone,
the box and points inside, a 10% wider box, points without a box) and measured how far each drawing moved from
the reference. The 24 drawings left out after the check by eye are the test:

| | Kept as references (45) | Left out (24) |
|---|---|---|
| Median spread (largest over the other prompts) | 0.21% of the diagonal | 1.35% |
| Over a threshold that 90% of the kept ones meet (3.78%) | 5 | 6 |

- **It is a weak signal.** A left-out person spreads more than a kept one only 69% of the time (50% would be
  chance). Using fewer prompts gives 54-65%, and picking the best of those after the fact would only fit
  noise.
- **Drawings that are wrong in the same way under every prompt spread least.** The dark figure whose drawing
  missed both arms moved 1.0 px; four of the seven people behind the chain-link fence moved under 1% of the
  diagonal.
- **Good references can spread a lot.** Three kept outlines moved 89-116 px, all under the points-only
  prompt, which loses the box: in one looked at closely, it drew a woman's uniform without her head and arm.
- **This tests the drawing procedure, not the raw model.** Every prompt's result is held within COCO's band
  and kept off other people, and the candidate closest to COCO's outline is chosen, which pulls the variants
  together. Without those limits the spread would be larger, for good and bad references alike; that is
  untested.

So a machine reference still needs a person to check it, as the 69 here were; disagreement between prompts
cannot replace that check. Speed on this laptop's CPU, measured with one pass and nothing else running: 1.43 s
to read a photo (median of 24) and 0.03 s per person and prompt, so the four extra prompts add about 0.1 s
per person.

## A reference drawn from the person model alone is badly off for one person in four

An audit cannot start the reference from the outline it is judging: an outline missing a head would give a
reference missing the head too. `independent.py` draws each reference from the person model only (its box,
points inside its mask, points on the other people it found) and repeats the test.

- **On the mentor's photos it no longer matches his verdicts.** The fire performer still lies closest (0.39%
  of the diagonal), but the bride now lies 357 px outside her reference, farther than all 19 rejected
  outlines. Her outline is not at fault: Segment Anything cut out her lower dress, and her upper body only as
  thin slivers. (Before stray pieces were dropped, on 4 December, those slivers made it look 28 px off.)
- **Across the 45 checked references, 12 such references are off by more than 1% of the diagonal (about
  8 px).** They are on the mentor's photos (7 of 17), partly hidden people (4 of 9) and one close pair (1 of
  7): people overlapping in action, or seen in pieces. None are among the single people or the crowd (0 of
  12). On the frisbee photo the reference takes in a neighbour's raised arm, and the person model's own mask
  is confused there too. Pieces smaller than 1% of the person are dropped first (see the held-out tests below).
- **Where the person model and the reference disagree, the reference is often wrong, but not always caught.**

  | Person model vs reference IoU below | Flagged | Of them badly off | Badly off and not flagged |
  |---|---|---|---|
  | 0.80 | 4 | 4 | 8 |
  | 0.85 | 6 | 6 | 6 |
  | 0.90 | 24 | 10 | 2 |

  A low agreement is a fair reason to send a person to a reviewer, but a high one does not make the reference
  safe. These cut-offs were looked at after the fact on 45 people.

So in an audit the distance measure should **point a reviewer at the places that differ, not fail an outline
by itself**, at least where people overlap or are partly hidden, until the reference is better there. Prompting
from both the outline and the person model, a stronger model (HQ-SAM, or ViT-L/H with the GPU), and the
mentor's verdicts on more outlines are the ways to test next. The references in `drawn/` stay valid for setting
the tolerance, because each was checked by eye.

## Which people the measure can judge in an audit

The bad references above share a cause that an audit can see without a reference: the person overlaps or
touches someone else, is drawn in pieces, or carries something. `independent.py` now records three plain
facts for each person and tests a rule that sends such people to a reviewer instead of judging them:

- **several parts**: the outline is drawn in more than one piece (partly hidden);
- **touches another person**: the outline comes within 1% of the diagonal of another annotation or of
  another person the model found (the distance was fixed before looking at the results);
- **carries something**: a backpack, umbrella, handbag or suitcase the person model found touches them.
  Whether that belongs to the person is a guideline question; one reference included a hiker's backpack
  that the checked reference left out.

| Send to a reviewer when | Sent (of 45 checked) | Badly off, sent (of 12) | Badly off, judged anyway | Good, sent |
|---|---|---|---|---|
| drawn in more than one part | 4 | 4 | 8 | 0 |
| touches another person | 25 | 11 | 1 | 14 |
| carries something | 8 | 3 | 9 | 5 |
| in pieces, touching someone or carrying something | 26 | 12 | 0 | 14 |

- **The rule catches every bad reference here.** Of the 19 people it would judge, 16 have a reference within
  1 px of the checked one; the others are 3.7, 4.2 and 7.1 px off (the last a tennis player behind the
  net). All three are more than the 3.1 px tolerance, so they could still be judged wrongly.
- **Four of the 19 are on the mentor's sheet, and the measure agrees with him on all four**: the fire
  performer lies at 0.39% of the diagonal, exactly at the tolerance, and his three rejected outlines at
  0.95-1.38%.
- **Most people still go to a reviewer**: 45 of the 68 people the model found, nearly all of the crowd
  (17 of 18) and of his busy action photos, but only 1 of the 8 single people.
- **Fitted after the fact, in part.** "Carries something" was added after seeing the one miss of the first
  two facts. The held-out tests below check the rule on photos it had not seen.

So the rule picks the people whose reference is most likely right, and everyone who overlaps, touches, is in
pieces or carries something goes to a reviewer with the places that differ marked. The held-out tests below
show that even for the people it picks, the reference is wrong about one time in eight, so no outline should
pass or fail on the measure alone.

## Testing the rule on photos it has not seen (4 December)

`fresh.py` built two kits of COCO photos none of the earlier work used: one to three people each, every person
at least 150 px tall and drawn in one piece, so mostly people the rule would judge itself. Every drawing was
checked by eye, and the verdicts saved (`fresh/review.json`, `fresh2/review.json`), before the rule was run.
Kit A kept 18 of 27 references and kit B 19 of 30. Of the 20 drawings left out, 14 took in something the
person held or stood behind (skis, a ski pole, rackets, frisbees, a bucket, a bag, a motorcycle's mirror);
the rest were blurred, feet in snow, a spike, or a neighbour's sleeve.

| | Kit A (18 checked) | Kit B (19 checked) |
|---|---|---|
| Reference from the person model alone badly off, as first built | 7 | not run |
| ... after dropping pieces smaller than 1% of the person | 1 | 2 |
| Of those, sent to a reviewer by the rule | 0 | 1 |
| People the rule judges | 16 | 13 |
| ... whose reference is within 6 px of the checked one | 15 | 12 |

- **The first run on kit A failed.** 7 of 18 references were badly off and the rule caught 1. Looked at,
  they were mostly right but carried stray specks on a racket, a sled, a skateboard, a curb or a chair,
  far from the person, which pushed the distance up. Pieces smaller than 1% of the person are now dropped,
  the size test `draw.py` already used. A first try that also required each piece to touch the person, as
  `draw.py` does, dropped real pieces such as the parts of partly hidden people, so only the size test is
  kept. The fix was made after seeing kit A, so kit A no longer counts as a clean test.
- **Kit B was untouched until the rule and the fix were final.** 2 of its 19 references are badly off; the
  rule sends one to a reviewer (a man photographing, who touches another person) and judges the other: a
  girl on a horse, whose reference takes in the saddle horn she grips (57 px off).
- **Both misses are people holding something the person model does not track**: plates in kit A, a saddle
  horn in kit B. The person model reports only backpacks, umbrellas, handbags and suitcases. Whether contact
  with any object the detector finds (it knows 80 kinds) catches such people should be tested on a third
  kit, not on these two.
- **Where the rule judges, the reference is right 27 times in 29**, within 6 px of the checked one; the two
  misses are 24 and 57 px off. That is good enough to choose which people the measure can judge, not to let
  it pass or fail an outline without a reviewer. The kits are small: 37 checked people.

## Sending anyone who touches an object to a reviewer does not work (4 December)

Both misses above were people holding something, so the person model now also reports every other object it
finds, by name (`things`), and `independent.py` records which ones touch each person. A third kit (`fresh3/`,
23 people, 14 references kept after the check by eye, none of its photos used before) tested the idea; the
rule was fixed before the kit was drawn.

| On kit C (14 checked, 2 badly off) | Bad references sent to a reviewer | People the rule judges | Sent, of the 23 people found |
|---|---|---|---|
| in pieces, touching someone or carrying something | 0 of 2 | 10 | 6 |
| in pieces, touching someone or touching any object | 1 of 2 | 1 | 21 |

- **Nearly everyone touches some object**: rackets, skateboards, skis, benches, chairs, a toothbrush, and once
  a blurred background the model took for a train. On the first kit the object rule sends 42 of the 45
  checked people to a reviewer, against 26 for the rule without it. It is dropped.
- **It would not have been enough anyway.** On kit C one bad reference touches no object: a snowshoer whose
  reference is 14 px off.
- **Across the two kits that were untouched when tested (B and C), the rule judges 23 people; for 3 of them
  the reference drawn from the person model alone is badly off (14, 39 and 57 px), and 20 are within 6 px.**
  So about one person in eight that the rule would judge has a wrong reference. The distance measure should
  therefore point a reviewer at the places that differ and never pass or fail an outline by itself, until
  the reference drawn from the person model is better (a stronger model with the GPU) or a person checks it.

## Two passes for the reference drawn from the person model (4 December)

The checked references are drawn with two Segment Anything passes; the reference drawn from the person model
used one. `independent.py --two-pass` uses two. A fourth kit (`fresh4/`, 23 people, 9 references kept after
the check by eye) was checked before either version ran on it. Kits B and C had been used to test the one-pass
version, but nothing was tuned on them for this comparison.

| Kit | Checked | Badly off: one pass | Badly off: two passes | Wrong among people the rule judges: one pass | Two passes |
|---|---|---|---|---|---|
| B | 19 | 2 | 2 | 1 of 13 | 1 of 13 |
| C | 14 | 2 | 0 | 2 of 10 | 0 of 10 |
| D | 9 | 0 | 0 | 0 of 9 | 0 of 9 |
| All three | 42 | 4 | 2 | 3 of 32 | 1 of 32 |

- **Two passes are never worse on any kit, and better on C.** On B the count is the same: the girl on the
  horse improves from 57 to 25 px off and the man photographing gets worse (44 to 56 px), but the rule sends
  him to a reviewer anyway.
- **The evidence is modest**: two fewer wrong references in 32, and the untouched kit D shows no difference.
- **Recommendation**: when the measure is wired in, draw the reference from the person model with two
  passes, the same method as the checked references, and still send every finding to a reviewer: one judged
  person in 32 has a wrong reference even so.
- Half the drawings left out of kit D took in sports equipment (a surfboard, a snowboard, ski bindings, a ball,
  two rackets, a skateboard): 7 of 14.

## Telling Segment Anything to avoid held objects does not help (4 December)

The most common reason a drawing was left out of the four held-out kits is that it took in something the person
held: 33 drawings, and the person model detects that object near the person for 32 of them. `--avoid-held`
(on `draw.py` and `independent.py`) adds points deep inside each object the person model finds, away from its
own mask of the person, as "not the person". Worn things (backpack, handbag, tie, baseball glove) are left
alone. The default output is unchanged, byte for byte.

- **For the checked drawings it does more harm than good.** Compared by eye on the four kits, it fixes 5 of
  the 33 (a ski, a frisbee, a snowshoe, a racket head, a skateboard) and partly fixes 3. Most rackets, skis,
  balls and the toothbrush stay in: an object gripped in the hand lies inside the person model's own mask, so
  it gets no point. It makes 9 good references worse: points on a board, a ski or a pole right beside the
  person cut into a shoe, a foot, a glove or a scarf.
- **For the reference drawn from the person model it is a wash.** With two passes, 3 of the 60 checked
  references are badly off without it and 4 with it: it fixes the girl's saddle horn and breaks a surfer's and
  a ski tourer's.
- **Both options stay off.** Keeping a held object out needs a better outline of the object than Mask R-CNN
  gives; a stronger segmentation model, once the GPU arrives, is the next thing to try.
