# Abilities

An ability is a way of working that the agent remembers. For example: "When I ask for a weekly summary, list decisions first, then open questions." The agent writes an ability after it has worked with the person, and opens it when a task needs it.

## What an ability is

- An ability has a name and a text. Two abilities may share a name.
- An account may have any number of abilities.
- The agent changes or removes an ability when the person asks.
- The Profile panel lists abilities for reading.

## Whose ability it is

An ability is either one bot's own or shared by the whole account. A bot sees its own abilities and the shared ones. It never sees another bot's own. The agent moves an ability between the two sets when the person asks. [bots.md](bots.md) has the details.

## Using abilities while the person is away

A scheduled run or a handoff run may use the bot's own abilities and the shared ones. That is the only way an ability runs while the person is away.

An ability never skips a confirmation. If an ability would send something on a website, the person still has to confirm it. See [confirmations.md](confirmations.md).

## Other rules

- Folio runs its built-in tools. It never runs code that a model wrote.
- Deleting the profile does not remove abilities.
- Deleting a bot removes its own abilities and keeps the shared ones.
- Deleting the account removes all of them.
