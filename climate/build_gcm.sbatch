#!/bin/bash
#SBATCH -J isone_cf
#SBATCH -c 4 --mem=48G
#SBATCH --time=06:00:00
#SBATCH -o logs/build_gcm_%A_%a.out
# One array task per line of $ISONE_CLIMATE/tasks_ok.tsv (written by: python climate/build_gcm.py --list)
read LINE SSP MEM < <(sed -n "$((SLURM_ARRAY_TASK_ID+1))p" $ISONE_CLIMATE/tasks_ok.tsv)
echo "$LINE $SSP $MEM on $(hostname)"
${PYTHON:-python} -u $ISONE_REPO/climate/build_gcm.py $LINE $SSP $MEM
