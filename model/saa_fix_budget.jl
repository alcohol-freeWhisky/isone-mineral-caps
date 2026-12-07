# Per-year CO2 cap for multi-year (SAA) cases. Loaded by run_cases.jl only when MACRO_PER_YEAR_CO2=1.
# Macro's CO2CapConstraint is  w_s * E_s <= Budget_s  per subperiod s, with only  sum_s Budget_s == rhs
# (Budget_s free) -> by default the cap binds on the K-year MEAN. Fixing Budget_s = w_s * rhs makes
# every year satisfy E_s <= rhs, matching the deterministic plans and the out-of-sample test.
# Implemented by redefining the PerfectForesight solve_case method (identical body + the fix);
# MacroEnergy source is not modified.
using MacroEnergy
const JuMP = MacroEnergy.JuMP
function MacroEnergy.solve_case(case::MacroEnergy.Case, opt::O, ::MacroEnergy.PerfectForesight) where O <: Union{MacroEnergy.Optimizer, Dict{Symbol, Dict{Symbol, Any}}}
    alg = MacroEnergy.solution_algorithm(case)
    @info("*** Perfect Foresight, $(nameof(typeof(alg))); PER-YEAR CO2 CAP (saa_fix_budget.jl) ***")
    model = MacroEnergy.generate_model(case, opt, alg)
    ct = MacroEnergy.CO2CapConstraint
    key = Symbol(string(ct) * "_Budget")
    nfix = 0
    for system in case.systems, n in filter(x -> x isa MacroEnergy.Node, system.locations)
        haskey(MacroEnergy.policy_budgeting_constraints(n), ct) || continue
        rhs = MacroEnergy.rhs_policy(n, ct)
        for w in MacroEnergy.subperiod_indices(n)
            JuMP.fix(n.policy_budgeting_vars[key][w], MacroEnergy.subperiod_weight(n, w) * rhs; force=true)
            nfix += 1
        end
        @info("fixed $(nfix) CO2 budgets at node $(MacroEnergy.id(n)): rhs=$(rhs), weights=$([MacroEnergy.subperiod_weight(n, w) for w in MacroEnergy.subperiod_indices(n)])")
    end
    nfix > 0 || error("saa_fix_budget.jl: no CO2 budget variables found")
    JuMP.optimize!(model)
    MacroEnergy.assert_solved(model)
    return (case, model)
end
