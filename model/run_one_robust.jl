# Numerically robust re-solve for cases where both the fast setting and crossover failed.
using MacroEnergy, Gurobi, Dates
c = ARGS[1]
run_case(c; log_file_path=joinpath(c, "run.log"), status_file_path=joinpath(c, "run_status.json"),
         optimizer=Gurobi.Optimizer,
         optimizer_attributes=("Method" => 2, "Crossover" => 0, "BarConvTol" => 1e-8,
                               "BarHomogeneous" => 1, "NumericFocus" => 2, "Threads" => 16))
println(now(), " status: ", read(joinpath(c, "run_status.json"), String))
