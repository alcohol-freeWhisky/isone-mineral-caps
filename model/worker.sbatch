#!/bin/bash
#SBATCH -J isone_macro
#SBATCH -c 16 --mem=48G
#SBATCH -o logs/worker_%A_%a.out
# usage (from a directory with logs/, after: source config/paths.env):
#   sbatch -p <partition> --time=HH:MM:SS --array=0-K model/worker.sbatch <task_list>
# Several array tasks share one list; each claims cases until the list is done or its time is nearly up.
module load julia/1.12.6 gurobi/12.0.3      # cluster-specific; any Julia 1.12 + Gurobi 12 works
export JULIA_CPU_TARGET=generic
LOCALD=${TMPDIR:-/tmp}/jdepot_${SLURM_JOB_ID}; mkdir -p $LOCALD
export JULIA_DEPOT_PATH=$LOCALD:${ISONE_JULIA_DEPOT:-$HOME/.julia}
export JULIA_PKG_PRECOMPILE_AUTO=0
trap "rm -rf $LOCALD" EXIT
END=$(squeue -h -j $SLURM_JOB_ID -o %e | head -1)
DEADLINE=$(date -d "$END" +%s 2>/dev/null || echo $(( $(date +%s) + 3600*4 )))
echo "host=$(hostname) part=$SLURM_JOB_PARTITION job=$SLURM_JOB_ID task=$SLURM_ARRAY_TASK_ID end=$END"
julia --project=$ISONE_REPO/environment $ISONE_REPO/model/run_cases.jl "$1" 16 $DEADLINE
