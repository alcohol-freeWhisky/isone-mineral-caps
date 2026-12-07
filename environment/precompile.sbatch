#!/bin/bash
#SBATCH -J isone_precompile
#SBATCH -c 8 --mem=32G --time=01:00:00
#SBATCH -o logs/precompile_%j.out
# Install and precompile the Julia environment once (generic CPU target, so it runs on any node type).
module load julia/1.12.6 gurobi/12.0.3      # cluster-specific
export JULIA_CPU_TARGET=generic
export JULIA_DEPOT_PATH=${ISONE_JULIA_DEPOT:-$HOME/.julia}
julia --project=$ISONE_REPO/environment -e 'using Pkg; Pkg.instantiate(); Pkg.precompile(); using MacroEnergy, Gurobi; println("OK")'
