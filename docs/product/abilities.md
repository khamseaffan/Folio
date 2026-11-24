# Abilities

An ability is a way of working the agent remembers. It is a bot's own or shared. A bot sees its own abilities and the shared ones, and never another bot's own. The shared abilities are the account's abilities from before bots. The agent moves an ability between the sets with `share_ability` and `make_ability_private`. Detail is in `docs/product/bots.md`. The agent writes it from practice with the person and opens it when the task needs it.

The agent updates an ability when the person says to change it. The agent removes an ability when the person says to remove it.

An ability has a name and a text. The agent creates it, and changes or removes it by its id. Two abilities may share a name. The agent reads the list of abilities with their text, so it needs no limit on opened abilities.

An account may have any number of abilities. The profile panel lists them for reading. Detail is in `docs/product/screens.md`.

A schedule the person told the agent to run may use a remembered ability. A handoff run and an acting heartbeat run may use the bot's own abilities and the shared ones in the same way. An ability runs while the person is away only as part of a schedule, a handoff run, or an acting heartbeat run.

A remembered ability that would submit still requires the confirmation in `docs/product/confirmations.md`.

This build runs the built-in tools. It does not run model-written code.

Deleting the profile does not remove abilities. Deleting a bot removes its own abilities and keeps the shared ones. Deleting the account removes all of them.
