---
name: rendered-overview
description:
  Decide on plans, PRs or issues one at a time, each shown as a rendered page.
disable-model-invocation: true
argument-hint: "[which plans, PRs or issues to decide on]"
---

# Rendered overview

Walk the user through a **queue** of decisions. Each turn settles one item: a
rendered page explains it, your reply recommends, and one question asks for the
decision.

Everywhere the user reads, a PR, MR, issue or card appears with its title. A
number alone means nothing to them.

## 1. Queue

List the items the arguments name; without arguments, the open decisions in this
conversation. Read each item's current state at its source and leave out the
ones already settled. An item comes after the ones it depends on; items that
conflict with each other sit next to each other; the rest keep the user's order.

Done when every item has a title, a link and a place in the order (`3 of 18`).

## 2. Study the item

Read the whole plan or diff, its comments, the issue it closes, and the code it
touches. Then test its claims in a scratch copy that you remove afterwards,
leaving the live system alone: reproduce the problem, try the change, recompute
the numbers. Look for what the author missed; that is what the user can't see
from the item itself.

Then fix the **action**: everything a yes sets off, up to the point where the
user has the benefit. That includes what stands in the way (a conflict, a
failing check) and what comes after (a switch, a setting to change by hand).

Done when every claim you will show is **observed** by you, worked out from a
source you can name, or marked as not tested; the action is complete; and you
can recommend accept, change or reject with a reason.

## 3. Render

Copy [`template.html`](template.html) (next to this file) into the scratchpad
and fill it in for someone who has never opened the code:

| Part             | Content                                                                                         |
| ---------------- | ----------------------------------------------------------------------------------------------- |
| Eyebrow          | Place in the queue, repository, ids. Add `revised` when you changed the item.                   |
| Heading          | The item's title, word for word, with the title of the issue it closes below it                 |
| Lead             | One or two sentences in plain words: what goes wrong today, what is different afterwards        |
| Comparison       | **Today** beside **Afterwards**, on one concrete example. The page is built around this.        |
| Evidence line    | How you know: observed, worked out from what, or not tested                                     |
| Why, Change      | The cause as pseudocode, the change as a trimmed diff; about ten lines each                     |
| Files            | Only when the diff leaves files out: each file and what happens to it                           |
| After the change | Only when the action has steps beyond merging or approving                                      |
| Not covered      | What stays broken or out of scope, and the title of the issue that tracks it, or that none does |

Draw the comparison in the item's own form: a UI as a small mock of its rows and
buttons, a command as its output, a calculation as a chart or table, behaviour
as a table of situations. Drop every part that has nothing to say.

Check the page at 728 px and at 390 px with the preview tool, then show it with
the inline-HTML render tool. In T3 Code these are `html_preview` and
`html_render`, which may first need loading through tool search. Pass the file's
`path`, or its contents as `html` when a path is refused; use the 728 px
`contentHeight` as the height, at most 2000; and set the `title` argument to the
place in the queue, the item's title and its ids.

Where no render tool exists, the same parts go into the reply as Markdown.

Done when both widths are free of cut-off text and sideways scrolling, and the
page is shown.

## 4. Ask

The page holds the explanation and the evidence. The reply adds, in this order:

1. From the second item on: what happened with the previous one, in a sentence
   or two.
2. This item's title with its links.
3. Your recommendation and its reason.
4. What you couldn't test, and any catch the user would regret finding out
   later.
5. In its own paragraph, one question that names the item by title and the whole
   action a yes sets off.

End the turn there. The next item waits for the answer.

## 5. Settle

- **Yes** ("lgtm", "go", "accepted"): yes to everything the question named, and
  only that. Check that the item hasn't changed since you studied it, act, and
  confirm the result at the source.
- **Yes, with a change**: work the change in, then act when it is unambiguous.
  When it alters what the item does, study and render the revised item and ask
  again.
- **A question or an objection**: test it before answering. If the user is
  right, say so, revise, and ask again.
- **No**: do what the user wants instead, or record the rejection at the source.

Once this item is decided and settled, take the next one from step 2. Until
then, stay on this one.

The queue ends when every item has a decision that is visible at its source.
Close with a table of every item by title, its decision, and anything still
waiting on someone.
