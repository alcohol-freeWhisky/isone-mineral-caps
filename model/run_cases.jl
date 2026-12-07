# Work-pool worker: claim and run MacroEnergy cases from a shared list until the list is
# exhausted or the job's deadline is near. Several SLURM jobs (any partition) share the list.
#   claim = atomic mkdir of <case>/.lock (holds job id + start time); a lock older than
#   STALE_H hours is treated as abandoned (e.g. preempted job) and re-claimed.
#   done  = run_status.json with OPTIMAL;  failed = <case>/.failed (not retried).
# Usage: julia --project=<env> run_cases.jl <task_list.txt> <threads> <deadline_unix_s>
using MacroEnergy, Gurobi, Dates
if get(ENV, "MACRO_PER_YEAR_CO2", "0") == "1"
    include(joinpath(@__DIR__, "saa_fix_budget.jl"))
end

const STALE_H = 3.0
const MIN_LEFT_S = 75 * 60          # do not start a case with less than this left
list, threads, deadline = ARGS[1], parse(Int, ARGS[2]), parse(Float64, ARGS[3])
jobtag = get(ENV, "SLURM_JOB_ID", "nojob") * "_" * get(ENV, "SLURM_ARRAY_TASK_ID", "0")

# MACRO_FALLBACK=robust (used for fixed-capacity out-of-sample runs): the fallback is a homogeneous
# barrier without crossover (the crossover fallback diverged on load-shedding-heavy cases), and a case
# still LOCALLY_SOLVED after it is accepted and marked <case>/.near_optimal instead of .failed.
const ROBUST = get(ENV, "MACRO_FALLBACK", "") == "robust"
# MACRO_FIRST_CROSSOVER=1: first attempt already runs crossover (for cases whose crossover-free barrier
# stalls sub-optimally, e.g. the robust min-max plans with dense per-year cost rows).
const FIRST_XOVER = get(ENV, "MACRO_FIRST_CROSSOVER", "0") == "1"
isdone(c) = (f = joinpath(c, "run_status.json"); isfile(joinpath(c, ".near_optimal")) || (isfile(f) && occursin("\"OPTIMAL\"", read(f, String))))

function claim(c)
    lock = joinpath(c, ".lock")
    try
        mkdir(lock)
    catch
        age_h = (time() - mtime(lock)) / 3600
        age_h < STALE_H && return false
        rm(lock; recursive=true, force=true)      # abandoned lock
        try mkdir(lock) catch; return false end
    end
    write(joinpath(lock, "owner"), "$jobtag $(now())\n")
    return true
end

cases = readlines(list)
order = vcat(cases[(hash(jobtag) % length(cases)) + 1:end], cases[1:(hash(jobtag) % length(cases))])
nrun = 0
for c in order
    deadline - time() < MIN_LEFT_S && (println(now(), " deadline near, stopping"); break)
    (isdone(c) || isfile(joinpath(c, ".failed"))) && continue
    claim(c) || continue
    isdone(c) && (rm(joinpath(c, ".lock"); recursive=true, force=true); continue)
    t0 = time()
    println(now(), " START ", c); flush(stdout)
    try
        run_case(c; log_file_path=joinpath(c, "run.log"), status_file_path=joinpath(c, "run_status.json"),
                 optimizer=Gurobi.Optimizer,
                 optimizer_attributes=("Method" => 2, "Crossover" => (FIRST_XOVER ? 1 : 0), "BarConvTol" => 1e-8,
                                       "Threads" => threads))
        st = read(joinpath(c, "run_status.json"), String)
        if !occursin("\"OPTIMAL\"", st)
            # fallback: Daniel's original settings (crossover on, tight tolerance), or robust barrier
            println(now(), ROBUST ? " RETRY-robust " : " RETRY-crossover ", c, " (first status not OPTIMAL)"); flush(stdout)
            for r in filter(x -> startswith(x, "results_"), readdir(c))
                mv(joinpath(c, r), joinpath(c, "nonoptimal_" * r); force=true)
            end
            run_case(c; log_file_path=joinpath(c, "run.log"), status_file_path=joinpath(c, "run_status.json"),
                     optimizer=Gurobi.Optimizer,
                     optimizer_attributes=ROBUST ?
                         ("Method" => 2, "Crossover" => 0, "BarConvTol" => 1e-8, "BarHomogeneous" => 1,
                          "NumericFocus" => 2, "Threads" => threads) :
                         ("Method" => 2, "Crossover" => 1, "BarConvTol" => 1e-10, "Threads" => threads))
            st = read(joinpath(c, "run_status.json"), String)
        end
        println(now(), " DONE ", c, " seconds=", round(time() - t0, digits=1),
                occursin("\"OPTIMAL\"", st) ? "" : "  NON-OPTIMAL")
        if !occursin("\"OPTIMAL\"", st)
            if ROBUST && occursin("LOCALLY_SOLVED", st)
                write(joinpath(c, ".near_optimal"), st)
            else
                write(joinpath(c, ".failed"), st)
            end
        end
    catch e
        msg = sprint(showerror, e)
        println(now(), " FAIL ", c, " ", msg)
        write(joinpath(c, ".failed"), "$jobtag $(now())\n$msg\n")
    end
    rm(joinpath(c, ".lock"); recursive=true, force=true)
    global nrun += 1
    flush(stdout)
end
println(now(), " worker exit, ran ", nrun)
