"""Simulation runner for Adaptive Cruise Control."""

import yaml
import pandas as pd
import math
from acc_system import AdaptiveCruiseControl


def run_simulation(config_path, sensor_path, output_path, tuned_gains=None):
    """
    Run ACC simulation.

    Args:
        config_path: Path to vehicle_params.yaml
        sensor_path: Path to sensor_data.csv
        output_path: Path for output CSV
        tuned_gains: Optional dict with tuned PID parameters
    """
    # Load configuration
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)

    # Apply tuned gains if provided
    if tuned_gains:
        config['pid_speed_tuned'] = tuned_gains['pid_speed']
        config['pid_distance_tuned'] = tuned_gains['pid_distance']

    # Load sensor data
    sensor_df = pd.read_csv(sensor_path)

    # Initialize ACC system
    acc = AdaptiveCruiseControl(config)

    dt = config['simulation']['dt']
    results = []

    # Initial state
    ego_speed = 0.0
    sim_distance = None  # Track simulated distance

    for idx, row in sensor_df.iterrows():
        time = row['time']

        # Get sensor readings
        lead_speed = row['lead_speed'] if pd.notna(row['lead_speed']) else None
        sensor_distance = row['distance'] if pd.notna(row['distance']) else None

        # Initialize distance when lead vehicle first appears
        if lead_speed is not None and sim_distance is None:
            sim_distance = sensor_distance

        # Compute ACC output
        accel_cmd, mode, dist_error = acc.compute(ego_speed, lead_speed, sim_distance, dt)

        # Calculate TTC
        ttc = None
        if lead_speed is not None and sim_distance is not None:
            relative_speed = ego_speed - lead_speed
            if relative_speed > 0:
                ttc = sim_distance / relative_speed

        # Record results
        results.append({
            'time': time,
            'ego_speed': round(ego_speed, 3),
            'acceleration_cmd': round(accel_cmd, 3),
            'mode': mode,
            'distance_error': round(dist_error, 3) if dist_error is not None else '',
            'distance': round(sim_distance, 3) if sim_distance is not None else '',
            'ttc': round(ttc, 3) if ttc is not None else ''
        })

        # Update ego speed for next iteration (physics model)
        ego_speed = max(0.0, ego_speed + accel_cmd * dt)

        # Update simulated distance based on relative speed (physics model)
        if lead_speed is not None and sim_distance is not None:
            relative_speed = ego_speed - lead_speed
            sim_distance = sim_distance - relative_speed * dt
        elif lead_speed is None:
            sim_distance = None  # Lead vehicle gone

    # Save results
    results_df = pd.DataFrame(results)
    results_df.to_csv(output_path, index=False)
    print(f"Saved simulation results to {output_path}")

    return results_df


if __name__ == '__main__':
    import os
    # Load tuned gains from tuning_results.yaml if it exists
    tuned = None
    if os.path.exists('./tuning_results.yaml'):
        with open('./tuning_results.yaml', 'r') as f:
            tuned = yaml.safe_load(f)
    run_simulation(
        './vehicle_params.yaml',
        './sensor_data.csv',
        './simulation_results.csv',
        tuned_gains=tuned
    )
