# Transpose

**Move your Spotify playlists to YouTube Music. Same songs, same order. Free.**

Leaving Spotify should not mean losing the songs you listen to every day. Transpose finds each of your songs on YouTube Music and rebuilds your playlists there.

<!-- Demo video goes here -->

<p align="center"><img src="docs/images/add.png" width="620" alt="Transpose with three playlists added and a button that says Match 10 songs"></p>

## What you get

- **All your playlists at once.** Add as many as you like, including your Liked Songs.
- **The right version.** It tells apart originals, remixes, covers, slowed versions, and Telugu, Tamil or Hindi versions of the same song.
- **It asks when it is not sure.** You pick the right song instead of finding a wrong one later.
- **The same order.** It checks every playlist after creating it.
- **Easy to keep up to date.** Run it again later and it adds only your new songs, on top. It never removes anything.
- **Private.** It runs on your own computer. No sign-up, no tracking.
- **Mac and Windows.**

On a real library of 1,650 songs, it matched 96% by itself in under three minutes. It asked about the other 4%.

## Before you start

You need:

- a Mac or Windows computer with Chrome, Edge or Firefox
- your Spotify account (the free plan is fine)
- a Google account for your playlists. We suggest a **spare one**, just to keep things separate.

## Step 1: Export your playlists from Spotify

1. Open [Exportify](https://exportify.net) and sign in with Spotify.
2. Click **Export All** to get every playlist in one ZIP file, or export only the ones you want.

## Step 2: Start Transpose

**Open a terminal.** It is already on your computer.

- **Mac:** press `Command` + `Space`, type `Terminal`, press `Return`.
- **Windows:** press the `Windows` key, type `PowerShell`, press `Enter`.

**The first time only,** install [uv](https://docs.astral.sh/uv/), the free tool that runs Transpose. Copy this line, paste it and press `Return` or `Enter`:

Mac:

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Windows:

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Then close the terminal and open it again.

**Start Transpose** with this line, on Mac and Windows:

```
uvx --from https://github.com/BsdSaiPrasad/Transpose/archive/refs/heads/main.zip transpose
```

Transpose opens in your browser. Keep the terminal open while you use it.

> Just curious? Click **Try it with sample songs**. You can look around without connecting an account.

## Step 3: Match your songs

Add the files from Exportify and click **Match**. If Transpose is not sure about a song, it shows you the options. Click **Listen** to compare, pick one, or paste a YouTube link.

<p align="center"><img src="docs/images/review.png" width="620" alt="The review step, with one song and three possible matches"></p>

## Step 4: Connect YouTube Music

Transpose shows you each click, for Mac and for Windows. You copy one piece of text from YouTube Music and paste it into Transpose. That lets it create the playlists for you.

<p align="center"><img src="docs/images/connect.png" width="620" alt="The connect step, with instructions for Mac and Windows"></p>

## Step 5: Listen

Your playlists are saved in the Google account you connected. Sign in with that account wherever you listen.

- **You have YouTube Premium:** just use YouTube Music. No ads, and it keeps playing when your phone is locked. If Premium is on your main account, open the playlist links there and save them to your library.
- **You do not have Premium:** YouTube Music is still free, with ads and limited background play. You can also try another free player that lets you sign in to YouTube, such as [Demus](https://demus.app). Ads differ from app to app.

In other players, sign in instead of importing a playlist link, because some import only the first 100 songs.

<p align="center"><img src="docs/images/done.png" width="620" alt="The last step, with three finished playlists marked Order checked"></p>

## Adding new songs later

- **In YouTube Music:** save a song to your playlist. It goes on top.
- **In Spotify:** add it there, export that playlist again and run Transpose again. It adds only what is new.

## Is it safe?

Yes, it was built to keep your information with you:

- **It stays on your computer.** Your login goes only to YouTube. It is never saved, and Transpose forgets it when your playlists are done.
- **It is open.** Anyone can read the code.
- **It only adds.** It never deletes your songs or playlists.

Three good habits:

1. **Use a spare Google account.** Your main one stays out of it.
2. **Keep the copied text to yourself.** It works like a password, so paste it only into Transpose.
3. **Sign out of YouTube Music** in the private window when you are done.

Good to know: Transpose is an independent project and is not made or approved by Spotify or YouTube. It uses YouTube Music the way your browser does, not an official connection. YouTube's terms may not allow that, and it could limit an account that does it. That is one more reason to use a spare one.

## Questions

**Does it download music?** No. It only builds playlists in your YouTube account.

**Is it really free?** Yes. There is nothing to buy.

**A song is wrong or missing. What can I do?** Remove or add it in YouTube Music like any other song. You can also [tell us about it](https://github.com/BsdSaiPrasad/Transpose/issues/new/choose), so it gets better for everyone.

**It says YouTube did not create the playlist.** YouTube sometimes limits new accounts, or accounts that made many playlists in one day. Wait a day or use another account. Your matches are saved.

**It says the account has no channel.** Open youtube.com with that account, click your picture and choose **Create a channel**. Then connect again.

**It stopped halfway.** Start it again with the same files. It continues where it stopped.

**A song asks for my age.** YouTube does that for some songs. Confirm once while you are signed in.

**What is the AI option in the review step?** An extra for people who already have an AI key. You do not need it.

**How do I remove everything?** Click **Delete saved data** in Transpose. Your YouTube playlists stay.

## Help make it better

Found a problem or have an idea? [Open an issue](https://github.com/BsdSaiPrasad/Transpose/issues/new/choose). Developers can start with [CONTRIBUTING.md](CONTRIBUTING.md).

Made by [BsdSaiPrasad](https://github.com/BsdSaiPrasad). Playlists are created with [ytmusicapi](https://github.com/sigma67/ytmusicapi). [MIT license](LICENSE), without warranty.
