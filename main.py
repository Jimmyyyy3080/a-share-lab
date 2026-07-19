#!/usr/bin/env python3
"""Entry point for production use — runs the bot in non-debug mode."""

from qq_bot.bot import main

if __name__ == "__main__":
    main(debug=False)
