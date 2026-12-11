#!/usr/bin/env bash
# Runs once when the Codespace is created: install ripgrep, agentread, and a public repo to search.
set -e
sudo apt-get update -qq
sudo apt-get install -y -qq ripgrep poppler-utils
pip install -q -e .
git clone -q --depth 1 https://github.com/django/django.git "$HOME/django-demo"
echo "ready: $(git -C "$HOME/django-demo" ls-files | wc -l) files in ~/django-demo"
