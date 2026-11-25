# Profile

The product language is English.

Knowledge for one account is a set of Markdown files. A note is a bot's own or shared. A bot sees its own notes and the shared ones, and never another bot's own. The shared notes belong to the account and every bot sees them. Detail is in `docs/product/bots.md`. A bot writes a new note into its own set unless the person says it is for everyone. A bot moves a note between the sets with `share_note` and `make_note_private`. The same name can exist as an own note and a shared note, and the bot sees its own first.

`profile.md` holds manner and working preferences. The bot's own `profile.md` and the shared one are both included in every model call of that bot. The shared one holds at most 20,000 characters and a bot's own holds at most 8,000, because they are sent on every call. A change that would make it longer is refused and the agent is told, so it can shorten the file or move facts into another file. Other files are created when their name is the right place for the knowledge. The name states what the file holds. Examples are `answer-bank.md` and `tracker.md`. When no existing file fits, a new file is created with a name that states the knowledge.

There is no cap on how many files an account may have. A file has no tags. It is a title and the text.

A stored fact is a short declarative form of what the person said. It keeps the substance.

The assistant writes that fact into the fitting file without asking.

The model is not given every file. It searches the words in the files and opens at most five. The two `profile.md` files are extra and always included. An opened file is sent as its text. A knowledge file is read whole.

The agent changes a file in one of three ways. It appends a new fact to the end of a file, which cannot damage what is there. It replaces one piece of text, which is refused unless that text appears exactly once in the file. It replaces the whole text, which is for a new file or a reorganised one. The agent opens at most five different files in one turn. A sixth is refused. A repeat of an opened file and the two `profile.md` files do not count. Code enforces the limit.

The person can read the files in the profile panel. Detail is in `docs/product/screens.md`. The person tells the agent to change a fact, delete a fact, or delete the profile, and the agent does so. Deleting the profile removes the bot's own notes and all the shared notes, and cannot be restored. The abilities and the other bots' own notes stay. The account and the bots remain.

When two facts disagree, the assistant says so and names which one it believes should go. It deletes one only after the person confirms. The model makes that judgment. Code has no separate gate for it.

Deleting a thread does not delete these files. Deleting a bot deletes its own notes and keeps the shared ones.
