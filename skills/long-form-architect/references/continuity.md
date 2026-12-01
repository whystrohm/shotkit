# Continuity: locks, and what must not change

In a short video one frame can be judged alone. In a long one the viewer sees the same
face forty times. If it changes, nothing else matters. Continuity is planned before the
first shot is made.

## Locks

A lock is one approved picture and one fixed sentence for a thing that appears in more
than one shot. Every shot that shows the thing names the lock.

| Kind | Gets a lock when | The picture | The sentence |
|---|---|---|---|
| `character` | The person is in two or more shots | Face and clothes, two views in one picture, in the piece's own light | Age, build, hair, the clothes, one mark that never changes |
| `place` | A scene happens there | The master still of that place | What is there, what it is made of |
| `prop` | The story turns on it, or it is seen close | One close picture | Size, material, colour, where it sits |
| `vehicle` | It is seen in two or more shots | Three sides in one picture | Type, colour, marks |
| `look` | Always, once per piece | One still that shows the look | The look paragraph |

Rules:

1. The sentence goes into a prompt word for word. Changing a phrase between shots is how
   two different people appear. In place of the sentence the validator also accepts the
   lock's picture under `# refs:`, or a frame of the same scene that shows the lock.
2. Make the lock picture in the look of the piece. A plain studio picture used as a
   reference gives flat light in every shot made from it.
3. One lock picture per thing. Two pictures of "the same" person made separately are
   two people.
4. A close shot of a face uses that person's lock. So does a shot of a named person
   with the face out of frame (a hand, a back, boots). Part of a person is still that
   person: the shot names their lock, and the review judges the hand against the lock
   picture.
5. Every person in the background is written as someone different. A model copies the
   reference face onto everyone it can.
6. Locks must agree with each other. A prop's picture is made in its place, as an edit
   of the place's lock, so the table and the lamp beside it are the same table and lamp.
   Two locks that show the same thing two ways will split every shot made from them.
7. A detail that sits on one side is named with its side: "a darn on the left elbow",
   "a scar over the right eye". Both views in a lock picture must show it the same way.
8. A lock picture carries everything in it into every shot: the season behind a person,
   the mud on a coat. Make it in the state the story starts in, in front of the right
   background.
9. A video generator may take a first frame and no reference pictures. Then a face
   holds only through its first frame. Every clip starts from an approved still.

## State

A thing can change during the story. Write the change as a state of the lock, with the
scene where it starts.

| Example | States |
|---|---|
| A coat | clean until scene 4, torn from scene 5 |
| A ring | not worn until scene 3, worn from scene 3 |
| A wound | none, fresh in scene 6, bandaged from scene 7 |

Each shot inherits the state from its scene. The prompt check reads the state: a still
of a lock in a new state has to say it. No tool looks at the picture for a state shown
early. A ring on a hand in scene 2 is for the reviewer to catch.

## Story time and screen time

A long piece may show scenes out of order. Give each scene a place in story time
(`story_order`). State follows story time, not the order on screen. A flash forward
that opens the film shows the torn coat.

## Per scene

- One hour and one light. See `coverage.md`.
- Who stands on which side, and where: "seated at the table", "standing by the door".
  A person does not change place between two shots without a shot of them moving.
- What each person wears, if it differs from their lock.
- The weather.

## The continuity check

Before a frame is accepted, compare it with:

1. The lock picture of every lock it names: the face, the clothes, the prop.
2. The scene's master, when the shot has `derives_from`: the light, the place, the
   weather. A shot with no `derives_from` may list the scene's master as a neighbour.
3. The shot before it and the shot after it in the cut, when they are in the same scene:
   do they join?
4. The state table: is the thing in the right state?

A frame can be a good picture and still fail. Say which lock it broke and what differs.

`visual-asset-critic` writes the result into the frame's critique as `compared_to`: each
picture it was held against, that picture's hash, and whether it holds. In a plan with
scenes, a shot in a scene cannot be accepted until it is compared with every lock it
names that has a picture on disk, and with its master when it has `derives_from` and the
master has a frame. A shot that names no locks, or a lock with no picture yet, owes no
comparison. The look lock is not listed under `compared_to`. If a lock picture is made
again, every frame accepted against the old one has to be looked at again, and the check
says which.

## Words that stay fixed

Titles, names and spoken lines are written once, in `story.md`. Prompts and captions
copy them. A name that is hard to say is also written the way it sounds, for a speech
generator.
