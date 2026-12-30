# dotfiles
My personal dotfiles for macOS managed with [chezmoi](https://chezmoi.io).

## Install

Run the command to install the dotfiles 👇🏼

```sh
curl -sfL https://raw.githubusercontent.com/paulonutor/dotfiles/main/setup.sh | bash
```

If you already ran the command before, you can use the alias:

```sh
dotfiles
```

## New Mac

Before running the install command:

1. Sign in to the App Store. The `personal` profile installs Infuse from there.

After it finishes:

1. Set up an SSH key for GitHub and [add it to your account](https://github.com/settings/keys). The Git config uses SSH for all GitHub URLs, so `dotfiles` and `chezmoi update` need it. Check it with `ssh -T git@github.com`.
2. Restore `~/.ssh/config.local` from your password manager and run `chmod 600 ~/.ssh/config.local`. It contains the private SSH hosts and is not part of this repository.
3. Log out and back in to apply all macOS settings.

## What's inside?

A lot of things! Here's a list of the most important ones 👇🏼:

- [Homebrew](https://brew.sh/)
- [Starship](https://starship.rs/)
- [Ghostty](https://ghostty.org/)
- [Zed](https://zed.dev/)

The installation script will define some macOS defaults, install `brew` packages, `casks` and setup the development environment.
