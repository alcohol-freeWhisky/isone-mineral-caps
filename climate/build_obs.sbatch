#!/bin/bash
#SBATCH -J isone_obs
#SBATCH --exclusive --mem=0 -c 64
#SBATCH --time=06:00:00
#SBATCH -o logs/build_obs_%j.out
# Submit from a directory that has logs/, after: source config/paths.env
${PYTHON:-python} -u $ISONE_REPO/climate/build_obs.py
