# locales

The text of the web client, one file per language. The chat itself is not
here: agents answer in the person's language on their own.

- `en.ts` is the source. Add a new text there first.
- Every other file has the type `Messages`, so TypeScript fails when a key
  is missing or extra. `pnpm typecheck` shows what to add.
- `client/src/lib/i18n.ts` lists the languages and picks one: the one the
  person chose in the sidebar, else the browser language, else English.

## Rules for translators

- Keep the names of things in the app in English, in every language:
  Agent (in Chinese, Japanese, and Korean), Coordinator, Research, Worker,
  Bots, Secrets, Harness, Model, Role, Reasoning effort and its levels
  (Low, High, ...), Context, API key, secret, passphrase, private key,
  Wallet. People who use this app know these words, and the agents use
  the same words in the chat.
- Translate the sentences around them, and plain words like Cancel,
  Delete, or Loading.
- Keep `{{name}}` and `<code>...</code>` as they are.
- Plurals: a key like `usedTools_one` / `usedTools_other` is one text.
  Give both forms, even in a language that has only one form.
