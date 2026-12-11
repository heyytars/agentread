#!/usr/bin/env bash
# Runs each time you open the terminal: show the demo straight away.
clear
echo "agentread live demo. Same search, three tools, real numbers."
echo
agentread demo QuerySet "$HOME/django-demo"
echo "Try your own:   agentread demo \"self.assert\" ~/django-demo"
echo "Other searches: TODO, deprecated, ValidationError, \"def get_\""
