# Dotfiles

This document provides context and instructions for AI coding agents working with this repository.

## Overview

This is a **personal dotfiles repository** for macOS, managed with [chezmoi](https://chezmoi.io). It contains configuration files, shell scripts, and automation for setting up and maintaining a development environment.

### Profiles

The repository supports **two profiles** configured during initial setup:

1. **`personal`**: Personal machine setup
2. **`work`**: Work machine setup

The profile is selected during `chezmoi init` via an interactive prompt and stored in `.chezmoi.yaml.tmpl`. Template files use `{{ if eq .profile "work" }}` and `{{ if eq .profile "personal" }}` conditionals to customize configuration based on the selected profile.

## Repository structure

```
.
├── .chezmoiroot             # Points chezmoi at the managed source subtree
├── .github/workflows/
│   └── check.yml            # Renders and checks both profiles
├── home/                    # Root of the chezmoi source state
│   ├── .chezmoi.yaml.tmpl
│   ├── .chezmoiignore
│   ├── dot_agents/skills/   # Agent skills (~/.agents/skills/)
│   │   ├── .chezmoiexternal.yaml  # Skills downloaded from other repositories
│   │   ├── create-readme/
│   │   ├── grill-me/
│   │   ├── independent-review/
│   │   ├── orchestrate/
│   │   ├── research-code/
│   │   └── usage-audit/
│   ├── dot_claude/          # Claude Code config (~/.claude/)
│   │   ├── CLAUDE.md        # Imports ~/.codex/AGENTS.md
│   │   └── symlink_skills   # symlink → ../.agents/skills
│   ├── dot_codex/
│   │   └── AGENTS.md        # Shared agent instructions (~/.codex/AGENTS.md)
│   ├── dot_config/          # Application configs (~/.config/)
│   │   ├── ghostty/
│   │   │   └── config.ghostty
│   │   ├── git/
│   │   │   └── ignore       # Global gitignore
│   │   ├── openlogi/
│   │   │   └── private_config.toml
│   │   ├── starship.toml
│   │   └── zed/
│   │       └── private_settings.json
│   ├── dot_gitconfig.tmpl   # Git config (~/.gitconfig)
│   ├── dot_local/bin/
│   │   └── executable_git-pullall
│   ├── dot_zprofile         # Zsh profile (~/.zprofile)
│   ├── dot_zshrc            # Zsh config (~/.zshrc)
│   ├── private_dot_ssh/
│   │   └── private_config   # Shared SSH settings; hosts live in unmanaged ~/.ssh/config.local
│   ├── run_onchange_after_setup-system.sh.tmpl
│   └── run_onchange_brew-packages.sh.tmpl
└── setup.sh
```

## Chezmoi Conventions

### File naming

- `dot_` prefix: creates a `.` file (e.g., `dot_zshrc`: `~/.zshrc`)
- `.tmpl` suffix: template file processed with Go templates
- `private_` prefix: removes group and world permissions from the target
- `executable_` prefix: makes the target executable
- `symlink_` prefix: creates a symlink; file content is the symlink target
- `run_once_` prefix: scripts that run once during chezmoi apply
- `run_onchange_` prefix: scripts that run when their content changes
- `after_` attribute: runs the script after files are updated (e.g., `run_onchange_after_`)
- `before_` attribute: runs the script before files are updated (e.g., `run_once_before_`)

### Key files

- `.chezmoiroot`: Declares `home/` as the root of the source state
- `home/.chezmoi.yaml.tmpl`: Chezmoi configuration template
- `home/.chezmoiignore`: Files to ignore by chezmoi when present
- `setup.sh`: Installation script

## Guidelines

### Making Changes

1. **Template Files**: When editing `.tmpl` files, preserve Go template syntax (e.g., `{{ .chezmoi.* }}`)
2. **Shell Scripts**: Follow existing shell script conventions (zsh compatible)
3. **Testing**: Use `chezmoi diff` to preview changes before applying
4. **Validation**: Run `chezmoi apply --dry-run` to test changes

### Best Practices

- **Preserve existing structure**: Don't reorganize files without explicit request
- **Maintain compatibility**: Changes should work on macOS and unix systems
- **Template variables**: Use chezmoi template variables when appropriate
- **Idempotency**: Scripts should be safe to run multiple times
- **Error handling**: Fail gracefully when writing scripts
- **Comments**: Don't leave disabled settings or code commented out. Short section headings and light documentation are fine.

## Development Workflow

When helping with this repository:

1. **Understand the change**: Know if it's a config, script, or template
2. **Locate the correct file**: Use chezmoi naming conventions
3. **Preserve templates**: Keep `{{ }}` syntax intact
4. **Test safely**: Use `--dry-run` flags

## Questions?

- [Chezmoi.io docs](https://chezmoi.io)
