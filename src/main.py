"""Where Vercel finds the website: it looks for a variable called `app` in this file."""

from playcards.web import create_app

app = create_app()
