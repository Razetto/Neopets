#!/bin/bash

sudo apt-get update && sudo apt-get install -y tree
tree -H '' -L 2 --noreport --dirsfirst -T 'Files' -I "index.html|.github" -o index.html