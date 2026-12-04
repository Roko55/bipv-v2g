using Dates, HiGHS, JSON, JuMP, SpineOpt

const CASES = ("no_vehicles", "uncontrolled", "smart_charging", "v2g")
const SOLVER = optimizer_with_attributes(HiGHS.Optimizer, "threads" => 1, "output_flag" => false)

stamp(t) = Dates.format(SpineOpt.start(t), dateformat"yyyy-mm-ddTHH:MM:SS")

function add_monthly_peak_cost!(model, config)
    tariff = config["red_tariff"]
    year = config["year"]
    @variable(model, 0 <= monthly_peak[1:12] <= config["import_limit_kw"])
    for (index, import_kw) in model.ext[:spineopt].variables[:unit_flow]
        string(index.unit.name) == "grid" && string(index.node.name) == "building" || continue
        time = SpineOpt.start(index.t)
        if Dates.year(time) == year && tariff["high_start_cet"] <= hour(time) < tariff["high_end_cet"]
            @constraint(model, import_kw <= monthly_peak[month(time)])
        end
    end
    @objective(model, Min, objective_function(model) + tariff["peak_eur_per_kw_month"] * sum(monthly_peak))
    return monthly_peak
end

function solve_cases(cases)
    config = JSON.parsefile("config.json")
    results = Dict()
    open("flows_and_states.csv", "w") do csv
        println(csv, "case,hour_cet,quantity,unit,node,value")
        for case in cases
            println("Solving Red tariff scenario ", case, " with HiGHS")
            model = run_spineopt(
                "sqlite:///inputs.sqlite", "sqlite:///results.sqlite";
                filters=Dict("scenario" => case), alternative=case, log_level=1,
                lp_solver=SOLVER, mip_solver=SOLVER, use_model_names=false,
            ) do m
                add_event_handler!(m, :model_about_to_solve) do built_model
                    add_monthly_peak_cost!(built_model, config)
                end
            end
            status = termination_status(model)
            status == JuMP.MOI.OPTIMAL || error("Scenario $case terminated with $status")
            variables = model.ext[:spineopt].variables
            for (index, variable) in variables[:unit_flow]
                println(csv, join((case, stamp(index.t), "flow_kw", index.unit.name, index.node.name, value(variable)), ','))
            end
            for (index, variable) in variables[:node_state]
                println(csv, join((case, stamp(index.t), "state_kwh", "-", index.node.name, value(variable)), ','))
            end
            results[case] = Dict("status" => string(status), "solver" => solver_name(model),
                                 "objective_eur" => objective_value(model))
        end
    end
    open("solver_status.json", "w") do file
        JSON.print(file, results, 2)
    end
end

solve_cases(isempty(ARGS) ? CASES : ARGS)
