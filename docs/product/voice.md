# Voice

The person can speak instead of typing. The audio is uploaded and turned into text by AssemblyAI. No screen changes that provider.

The text appears in the message box. It becomes a chat message only when the person sends it.

The transcription is a model call. It writes a usage record and counts toward the usage cap ([models.md](models.md)). If usage is missing, it is stored as missing.

The audio is discarded as soon as the text exists. It is not stored and does not count toward the storage limit.
