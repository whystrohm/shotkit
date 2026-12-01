# Coverage: how one scene becomes shots

A scene with people in it is filmed from several positions so it can be cut. Plan the
positions first. The shots follow.

## Setups

Use these exact names in a shot's `setup`.

| Setup | What it is | Use |
|---|---|---|
| `establishing` | The place from outside or far off | Once, when a place is first seen |
| `master` | Everyone in the scene, in the place, in one frame | Every scene has one. It is made first. |
| `two-shot` | Two people in one frame | The exchange, when both reactions matter |
| `over-shoulder` | Past one person onto the other | Talk. Always in pairs, one each way. |
| `single` | One person, close | The line that matters, and the listening face |
| `insert` | A hand, an object, a detail | What the story needs the viewer to notice |
| `reaction` | A face that is not speaking | Cut to it on someone else's line |
| `cutaway` | Something outside the action | To cover a jump in time |
| `pov` | What a person sees | Sparingly |

A scene of talk needs at least: one master, a pair of over-shoulders, a single on each
person, one insert. That is six shots.

## The line

Draw a line between the two people. Keep the camera on one side of it for the whole
scene. Person A is then on the left looking right in every shot, and person B on the
right looking left. Write which side each person is on in the scene, once, and every
shot inherits it.

If the same two people meet again later, keep them on the same sides.

## Lenses

Pick three focal lengths for the whole piece and use nothing else. The plan takes four
at most, in `project.lenses_mm`, and a shot with a lens outside that set is an error. A
usual set: 28 mm for wides and masters, 40 mm for two people and mediums, 85 mm for
faces and details. Write the number in each shot's `lens_mm`. One set of lenses is a
large part of why a piece looks like one piece.

## One light and one hour per scene

Each scene names one hour and one main source of light, with its direction: "late
afternoon, low sun from the left". Every shot in the scene inherits it. A scene whose
shots disagree about the light reads as shots from different films.

## Camera behaviour

Decide it per place, not per shot. For example: on the boat the camera is hand-held and
rolls with the deck, in the office it is on a tripod and level. A move needs a reason
inside the shot: someone walks, a car passes. The same slow push-in on every shot is
the mark of a generated reel.

## How coverage is made when the pictures are generated

1. Make the master as a still, from the lock pictures of the people and the place.
2. Make each other setup as an edit of the master: same place, same light, same
   clothes, a new camera position. One generation plus edits holds together. Separate
   generations of "the same" scene drift apart.
3. A shot made this way carries `derives_from` with the master's id.
4. Animate each still by itself.

## How coverage is made on a real shoot

The same list is the shoot list. Group it by place, then by light, then by setup, so
the crew moves the camera as few times as possible. `sk export` writes the list in the
order of the cut. Sorting it for the shoot is not built yet.

## Pace inside a scene

- Start on the master or the establishing shot, so the viewer knows where everyone is.
- Go closer as the scene gets more important.
- Hold a shot through a full line. Cut on a look or a movement.
- Come back to the master when someone moves or someone new arrives.
