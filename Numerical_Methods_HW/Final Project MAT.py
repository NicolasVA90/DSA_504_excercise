import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon


def simulate_corridor(
    rel_offsets: np.ndarray,
    *,
    cycle_length: float = 60.0,
    green_time: float = 34.0,
    n_intersections: int = 4,
    spacing_m: float = 400.0,
    speed_kmh: float = 50.0,
    arrival_rate_veh_per_s: float = 0.08,
    stop_penalty_w: float = 25.0,
    sim_horizon_s: float = 600.0,
    dt: float = 0.5,
    seed: int = 42,
) -> dict:
    """
    Simulate a one-way arterial corridor of N intersections with relative offsets
    referenced to master intersection 0, wrapped modulo cycle_length.
    Returns per-vehicle average delay (s), average stops, and scaled objective f(x).
    """
    rng = np.random.default_rng(seed)
    speed_mps = speed_kmh / 3.6
    link_travel_time = spacing_m / speed_mps  # 28.8 s for 400 m at 50 km/h

    # Absolute green-start offsets: phi_0 = 0, phi_i = sum_{m=1..i} rel_offset_m (mod C)
    abs_offsets = np.zeros(n_intersections)
    if n_intersections > 1:
        abs_offsets[1:] = np.cumsum(np.mod(rel_offsets, cycle_length)) % cycle_length

    # Generate Poisson vehicle arrivals at entry node (intersection 0)
    n_steps = int(sim_horizon_s / dt)
    times = np.arange(n_steps) * dt
    arrivals_mask = rng.random(n_steps) < (arrival_rate_veh_per_s * dt)
    arrival_times_0 = times[arrivals_mask]

    veh_times = arrival_times_0.copy()
    total_delay_s = 0.0
    total_stops = 0.0

    queue_clear_time = np.zeros(n_intersections)
    sat_headway = 1.8

    for i in range(n_intersections):
        if i > 0:
            veh_times = veh_times + link_travel_time

        for idx in range(len(veh_times)):
            arr_t = veh_times[idx]
            phase_t = (arr_t - abs_offsets[i]) % cycle_length
            is_green = phase_t < green_time

            if is_green:
                start_service = max(arr_t, queue_clear_time[i])
                wait = max(0.0, start_service - arr_t)
                if wait > 1e-6:
                    total_stops += 1.0
            else:
                time_to_green = cycle_length - phase_t
                green_start_t = arr_t + time_to_green
                start_service = max(green_start_t, queue_clear_time[i])
                wait = max(0.0, start_service - arr_t)
                total_stops += 1.0

            queue_clear_time[i] = start_service + sat_headway
            total_delay_s += wait
            veh_times[idx] = start_service

    n_veh = max(1, len(arrival_times_0))
    avg_delay_per_veh = total_delay_s / n_veh
    avg_stops_per_veh = total_stops / n_veh

    # Corridor objective f(x) = avg_delay + w * avg_stops
    objective = avg_delay_per_veh + stop_penalty_w * avg_stops_per_veh

    return {
        "objective": objective,
        "avg_delay": avg_delay_per_veh,
        "avg_stops": avg_stops_per_veh,
        "abs_offsets": abs_offsets,
        "link_travel_time": link_travel_time,
        "n_vehicles": n_veh,
    }


def central_finite_difference_gradient(
    x: np.ndarray,
    h: float,
    cycle_length: float,
    sim_kwargs: dict,
) -> np.ndarray:
    """
    Approximate df/dx_j using central finite differences:
    (f(x + h*e_j) - f(x - h*e_j)) / (2*h)
    """
    grad = np.zeros_like(x, dtype=float)
    for j in range(len(x)):
        e_j = np.zeros_like(x, dtype=float)
        e_j[j] = 1.0

        x_plus = np.mod(x + h * e_j, cycle_length)
        x_minus = np.mod(x - h * e_j, cycle_length)

        f_plus = simulate_corridor(x_plus, cycle_length=cycle_length, **sim_kwargs)["objective"]
        f_minus = simulate_corridor(x_minus, cycle_length=cycle_length, **sim_kwargs)["objective"]

        grad[j] = (f_plus - f_minus) / (2.0 * h)
    return grad


def optimize_offsets_gradient_descent(
    x0: np.ndarray,
    *,
    alpha: float = 0.05,
    n_iter: int = 200,
    h: float = 1.0,
    cycle_length: float = 60.0,
    sim_kwargs: dict,
) -> tuple[np.ndarray, list[float]]:
    """
    Run gradient descent with offset projection modulo cycle_length.
    """
    x = np.mod(x0.astype(float), cycle_length)
    history = []

    for _ in range(n_iter):
        res = simulate_corridor(x, cycle_length=cycle_length, **sim_kwargs)
        history.append(res["objective"])

        grad = central_finite_difference_gradient(
            x, h=h, cycle_length=cycle_length, sim_kwargs=sim_kwargs
        )
        x = np.mod(x - alpha * grad, cycle_length)

    return x, history


def plot_time_space_diagram(
    abs_offsets: np.ndarray,
    cycle_length: float,
    green_time: float,
    spacing_m: float,
    speed_kmh: float,
    title: str,
    show_green_wave: bool = False,
    ax=None,
):
    """
    Plot a simplified time-space diagram across the 4 intersections (0 to 1200 m).
    """
    if ax is None:
        _, ax = plt.subplots(figsize=(6.5, 4.2))

    n_int = len(abs_offsets)
    distances = np.arange(n_int) * spacing_m
    horizon = 120.0
    speed_mps = speed_kmh / 3.6
    dt_link = spacing_m / speed_mps

    for i, d in enumerate(distances):
        t = 0.0
        while t < horizon:
            phase_pos = (t - abs_offsets[i]) % cycle_length
            is_green = phase_pos < green_time
            color = "#1b9e77" if is_green else "#e74c3c"
            ax.plot(
                [t, min(t + 1.0, horizon)],
                [d, d],
                color=color,
                linewidth=5,
                solid_capstyle="butt",
            )
            t += 1.0

    t_start = 10.0
    t_curr = t_start
    xs, ys = [t_curr], [0.0]

    for i in range(1, n_int):
        t_arr = t_curr + dt_link
        phase_arr = (t_arr - abs_offsets[i]) % cycle_length
        if phase_arr < green_time:
            t_dep = t_arr
        else:
            t_dep = t_arr + (cycle_length - phase_arr)

        xs.append(t_arr)
        ys.append(distances[i])
        if t_dep > t_arr:
            xs.append(t_dep)
            ys.append(distances[i])
        t_curr = t_dep

    ax.plot(xs, ys, "--", color="#111827", linewidth=2.0, label="Platoon Trajectory")

    if show_green_wave:
        band_t0 = [t_start - 4.0, t_start + 6.0]
        band_t1 = [
            band_t0[0] + (n_int - 1) * dt_link,
            band_t0[1] + (n_int - 1) * dt_link,
        ]
        poly = Polygon(
            [
                (band_t0[0], 0.0),
                (band_t0[1], 0.0),
                (band_t1[1], distances[-1]),
                (band_t1[0], distances[-1]),
            ],
            closed=True,
            facecolor="#10b981",
            alpha=0.20,
            edgecolor="#059669",
            linewidth=1.5,
            label="Green Wave Band",
        )
        ax.add_patch(poly)

    ax.set_yticks(distances)
    ax.set_yticklabels([f"I{i+1} ({int(d)} m)" for i, d in enumerate(distances)])
    ax.set_xlim(0, horizon)
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Corridor Distance (m)")
    ax.set_title(title)
    ax.legend(loc="upper left")
    ax.grid(True, linestyle=":", alpha=0.5)


if __name__ == "__main__":
    CYCLE_LENGTH = 60.0
    GREEN_TIME = 34.0
    N_INTERSECTIONS = 4
    SPACING_M = 400.0
    SPEED_KMH = 50.0

    base_sim_kwargs = {
        "green_time": GREEN_TIME,
        "n_intersections": N_INTERSECTIONS,
        "spacing_m": SPACING_M,
        "speed_kmh": SPEED_KMH,
        "arrival_rate_veh_per_s": 0.08,
        "stop_penalty_w": 25.0,
        "sim_horizon_s": 600.0,
        "dt": 0.5,
        "seed": 42,
    }

    x_init = np.array([15.0, 22.0, 10.0])
    baseline_res = simulate_corridor(x_init, cycle_length=CYCLE_LENGTH, **base_sim_kwargs)

    x_opt, hist_005 = optimize_offsets_gradient_descent(
        x_init,
        alpha=0.05,
        n_iter=200,
        h=1.0,
        cycle_length=CYCLE_LENGTH,
        sim_kwargs=base_sim_kwargs,
    )
    opt_res = simulate_corridor(x_opt, cycle_length=CYCLE_LENGTH, **base_sim_kwargs)

    _, hist_002 = optimize_offsets_gradient_descent(
        x_init, alpha=0.02, n_iter=200, h=1.0, cycle_length=CYCLE_LENGTH, sim_kwargs=base_sim_kwargs
    )
    _, hist_015 = optimize_offsets_gradient_descent(
        x_init, alpha=0.15, n_iter=200, h=1.0, cycle_length=CYCLE_LENGTH, sim_kwargs=base_sim_kwargs
    )

    surge_kwargs = dict(base_sim_kwargs)
    surge_kwargs["arrival_rate_veh_per_s"] = base_sim_kwargs["arrival_rate_veh_per_s"] * 1.20
    surge_base = simulate_corridor(x_init, cycle_length=CYCLE_LENGTH, **surge_kwargs)
    surge_opt = simulate_corridor(x_opt, cycle_length=CYCLE_LENGTH, **surge_kwargs)

    print("=== CORRIDOR SIMULATION RESULTS ===")
    print(f"Optimal relative offsets (mod {CYCLE_LENGTH}s): {np.round(x_opt, 2)}")
    print(
        f"Average delay: {baseline_res['avg_delay']:.2f} s -> {opt_res['avg_delay']:.2f} s "
        f"({(opt_res['avg_delay'] - baseline_res['avg_delay']) / baseline_res['avg_delay'] * 100:.1f}%)"
    )
    print(
        f"Average stops: {baseline_res['avg_stops']:.2f} -> {opt_res['avg_stops']:.2f} "
        f"({(opt_res['avg_stops'] - baseline_res['avg_stops']) / baseline_res['avg_stops'] * 100:.1f}%)"
    )
    print(
        f"+20% Demand Surge | Stops: {surge_base['avg_stops']:.2f} -> {surge_opt['avg_stops']:.2f} "
        f"({(surge_opt['avg_stops'] - surge_base['avg_stops']) / surge_base['avg_stops'] * 100:.1f}%)"
    )

    # 1. Convergence and step-size sensitivity plot
    plt.figure(figsize=(8, 4.5))
    plt.plot(hist_005, label="Selected Step Size (α = 0.05)", linewidth=2.2)
    plt.plot(hist_002, "--", label="Conservative Step Size (α = 0.02)", linewidth=1.8)
    plt.plot(hist_015, label="Large Step Size (α = 0.15) — Oscillatory Behavior", linewidth=1.5, alpha=0.85)
    plt.xlabel("Iteration (k)")
    plt.ylabel("Objective Cost f(x^(k))")
    plt.title("Gradient Descent Convergence and Step-Size Sensitivity")
    plt.legend()
    plt.grid(True, linestyle=":", alpha=0.6)
    plt.tight_layout()
    plt.savefig("gradient_descent_convergence.png", dpi=200)

    # 2. Time-space diagram
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), sharey=True)
    plot_time_space_diagram(
        baseline_res["abs_offsets"],
        CYCLE_LENGTH,
        GREEN_TIME,
        SPACING_M,
        SPEED_KMH,
        "Uncoordinated Baseline",
        show_green_wave=False,
        ax=axes[0],
    )
    plot_time_space_diagram(
        opt_res["abs_offsets"],
        CYCLE_LENGTH,
        GREEN_TIME,
        SPACING_M,
        SPEED_KMH,
        "Optimized Green Wave",
        show_green_wave=True,
        ax=axes[1],
    )
    axes[1].set_ylabel("")
    plt.tight_layout()
    plt.savefig("time_space_diagram.png", dpi=200)
    plt.show()