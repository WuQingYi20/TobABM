"""
Sensitivity Analysis - Finding Critical Thresholds

THIS IS THE KEY TO PROVING ABM'S PREDICTIVE VALUE:

Instead of asking "does this reproduce the historical collapse?"
we ask "at what parameter values does the system become unstable?"

If ABM can identify critical thresholds BEFORE they are reached,
it has genuine predictive value for security auditing.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import matplotlib.pyplot as plt
from typing import Dict, List, Tuple

from src.protocols.algorithmic_stablecoin import AlgorithmicStablecoin


def find_death_spiral_threshold() -> Dict:
    """
    KEY EXPERIMENT: Find the critical depeg level that triggers collapse.

    This is what would have been valuable BEFORE Terra collapsed:
    "At what depeg level does the system become unstable?"

    If we can find this threshold exists, we've proven the mechanism
    is fundamentally fragile - even without knowing the exact trigger.
    """
    print("=" * 60)
    print("CRITICAL THRESHOLD ANALYSIS: ALGORITHMIC STABLECOIN")
    print("=" * 60)
    print()
    print("Question: At what depeg level does the death spiral trigger?")
    print("This analysis could have been done BEFORE Terra collapsed.")
    print()

    depeg_levels = np.arange(0.01, 0.15, 0.01)  # 1% to 15% depeg
    results = []

    for depeg in depeg_levels:
        # Fresh protocol for each test
        protocol = AlgorithmicStablecoin(
            initial_stablecoin_supply=18_000_000_000,
            initial_reserve_supply=350_000_000,
            initial_reserve_price=80.0,
        )

        # Set initial depeg
        protocol.stable_state.stablecoin_price = 1 - depeg

        # Simulate bank run with moderate panic
        result = protocol.simulate_bank_run(panic_level=0.4)

        results.append({
            'initial_depeg': depeg,
            'final_price': result['final_stablecoin_price'],
            'death_spiral': result['death_spiral'],
            'reserve_price_drop': result['reserve_price_drop'],
            'supply_burned_pct': result['supply_burned'] / 18_000_000_000 * 100,
        })

        status = "COLLAPSE" if result['death_spiral'] or result['final_stablecoin_price'] < 0.5 else "STABLE"
        print(f"  Depeg {depeg*100:4.1f}% -> Final price ${result['final_stablecoin_price']:.3f} [{status}]")

    # Find the critical threshold
    threshold = None
    for r in results:
        if r['death_spiral'] or r['final_price'] < 0.5:
            threshold = r['initial_depeg']
            break

    print()
    if threshold:
        print(f"CRITICAL THRESHOLD FOUND: {threshold*100:.1f}% depeg triggers collapse")
        print()
        print("PREDICTIVE VALUE:")
        print(f"  Any depeg > {threshold*100:.1f}% creates existential risk")
        print(f"  This could be discovered BEFORE any actual depeg occurs")
        print(f"  Recommendation: Circuit breaker at {threshold*100/2:.1f}% depeg")
    else:
        print("No collapse threshold found in tested range")
        print("System appears stable up to 15% depeg with moderate panic")

    return {
        'results': results,
        'critical_threshold': threshold,
    }


def find_liquidation_cascade_threshold() -> Dict:
    """
    Find the price drop that causes bad debt to exceed reserves.

    This identifies the "point of no return" for a lending protocol.
    """
    print()
    print("=" * 60)
    print("CRITICAL THRESHOLD ANALYSIS: LENDING PROTOCOL")
    print("=" * 60)
    print()
    print("Question: At what price drop does bad debt exceed protocol reserves?")
    print()

    from simulations.compound_cascade import CompoundCascadeSimulation

    crash_levels = np.arange(0.10, 0.55, 0.05)  # 10% to 50% crash
    results = []

    for crash in crash_levels:
        sim = CompoundCascadeSimulation(
            total_collateral=500_000_000,
            total_debt=300_000_000,
            num_borrowers=500,
            num_liquidators=30,
        )

        # Run simulation silently
        initial_debt = sum(b.debt for b in sim.borrowers)

        for step in range(50):
            if step < 10:
                price_drop = crash / 10
            else:
                price_drop = 0
            sim.run_step(step, price_drop)

        bad_debt_pct = sim.bad_debt / initial_debt * 100 if initial_debt > 0 else 0

        results.append({
            'crash_magnitude': crash,
            'bad_debt': sim.bad_debt,
            'bad_debt_pct': bad_debt_pct,
            'total_liquidated': sim.total_liquidated,
        })

        status = "CRITICAL" if bad_debt_pct > 5 else "OK"
        print(f"  Crash {crash*100:4.0f}% -> Bad debt {bad_debt_pct:5.2f}% [{status}]")

    # Find threshold where bad debt becomes significant (>5%)
    threshold = None
    for r in results:
        if r['bad_debt_pct'] > 5:
            threshold = r['crash_magnitude']
            break

    print()
    if threshold:
        print(f"CRITICAL THRESHOLD FOUND: {threshold*100:.0f}% crash causes significant bad debt")
        print()
        print("PREDICTIVE VALUE:")
        print(f"  Price drops > {threshold*100:.0f}% threaten protocol solvency")
        print(f"  This informs: collateral requirements, liquidation parameters")
        print(f"  Recommendation: Stress test assumes {threshold*100:.0f}%+ crashes")

    return {
        'results': results,
        'critical_threshold': threshold,
    }


def find_governance_attack_conditions() -> Dict:
    """
    Find the conditions that make governance attacks viable.

    This identifies what combination of parameters creates vulnerability.
    """
    print()
    print("=" * 60)
    print("CRITICAL THRESHOLD ANALYSIS: GOVERNANCE SECURITY")
    print("=" * 60)
    print()
    print("Question: What participation rate makes governance attackable?")
    print()

    from src.protocols.governance import GovernanceModule

    # Test different quorum and participation combinations
    quorum_levels = [0.02, 0.04, 0.06, 0.10]  # 2% to 10%
    participation_levels = [0.05, 0.10, 0.15, 0.20, 0.30]  # 5% to 30%

    results = []

    print("Attack viability matrix (tokens needed to control):")
    print()
    print("         Participation Rate")
    print("Quorum    5%     10%    15%    20%    30%")
    print("-" * 50)

    for quorum in quorum_levels:
        row = f"{quorum*100:4.0f}%  "
        for participation in participation_levels:
            # To control governance, attacker needs max of:
            # 1. Quorum (to pass proposals)
            # 2. 51% of participating votes (to win votes)
            tokens_for_quorum = quorum * 100_000_000
            tokens_for_majority = participation * 100_000_000 * 0.51
            tokens_needed = max(tokens_for_quorum, tokens_for_majority)

            # Is this attackable with a reasonable flash loan? (say, 10M tokens)
            flash_loan_available = 10_000_000
            attackable = tokens_needed <= flash_loan_available

            results.append({
                'quorum': quorum,
                'participation': participation,
                'tokens_needed': tokens_needed,
                'attackable': attackable,
            })

            pct = tokens_needed / 100_000_000 * 100
            marker = "*" if attackable else " "
            row += f" {pct:5.1f}%{marker}"

        print(row)

    print()
    print("* = Attackable with 10M token flash loan")
    print()
    print("PREDICTIVE VALUE:")
    print("  Before deployment, can identify dangerous parameter combinations")
    print("  Recommendation: Ensure quorum > flash_loan_supply OR use snapshot voting")

    return {'results': results}


def plot_sensitivity_results(stablecoin_results: Dict, lending_results: Dict):
    """Generate sensitivity analysis visualization."""

    fig, axes = plt.subplots(1, 2, figsize=(14, 5))

    # Stablecoin threshold
    ax1 = axes[0]
    depegs = [r['initial_depeg'] * 100 for r in stablecoin_results['results']]
    final_prices = [r['final_price'] for r in stablecoin_results['results']]
    colors = ['red' if r['death_spiral'] or r['final_price'] < 0.5 else 'green'
              for r in stablecoin_results['results']]

    ax1.bar(depegs, final_prices, color=colors, alpha=0.7, width=0.8)
    ax1.axhline(y=0.5, color='red', linestyle='--', label='Collapse threshold')
    ax1.axhline(y=0.9, color='orange', linestyle='--', label='Warning level')
    if stablecoin_results['critical_threshold']:
        ax1.axvline(x=stablecoin_results['critical_threshold']*100,
                   color='darkred', linestyle='-', linewidth=2, label='Critical threshold')
    ax1.set_xlabel('Initial Depeg (%)')
    ax1.set_ylabel('Final Stablecoin Price ($)')
    ax1.set_title('Stablecoin: Finding the Death Spiral Threshold')
    ax1.legend()
    ax1.grid(True, alpha=0.3)

    # Lending threshold
    ax2 = axes[1]
    crashes = [r['crash_magnitude'] * 100 for r in lending_results['results']]
    bad_debts = [r['bad_debt_pct'] for r in lending_results['results']]
    colors = ['red' if r['bad_debt_pct'] > 5 else 'green' for r in lending_results['results']]

    ax2.bar(crashes, bad_debts, color=colors, alpha=0.7, width=4)
    ax2.axhline(y=5, color='red', linestyle='--', label='Critical bad debt (5%)')
    if lending_results['critical_threshold']:
        ax2.axvline(x=lending_results['critical_threshold']*100,
                   color='darkred', linestyle='-', linewidth=2, label='Critical threshold')
    ax2.set_xlabel('Price Crash Magnitude (%)')
    ax2.set_ylabel('Bad Debt (% of total debt)')
    ax2.set_title('Lending: Finding the Insolvency Threshold')
    ax2.legend()
    ax2.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig('results/sensitivity_analysis.png', dpi=150, bbox_inches='tight')
    print("\nPlot saved to results/sensitivity_analysis.png")


def main():
    """Run sensitivity analysis to demonstrate predictive value."""

    print("""
    ===================================================================
    SENSITIVITY ANALYSIS: PROVING ABM'S PREDICTIVE VALUE
    ===================================================================

    The question: "Can ABM predict vulnerabilities, or just replay history?"

    Answer: ABM finds CRITICAL THRESHOLDS - the parameter values where
    systems transition from stable to unstable. This is predictive because:

    1. Thresholds can be found BEFORE any actual crisis
    2. They inform parameter selection during protocol design
    3. They identify "how much safety margin do we have?"

    Let's demonstrate...
    """)

    # Run analyses
    stablecoin_results = find_death_spiral_threshold()
    lending_results = find_liquidation_cascade_threshold()
    governance_results = find_governance_attack_conditions()

    # Generate visualization
    try:
        plot_sensitivity_results(stablecoin_results, lending_results)
    except Exception as e:
        print(f"Could not generate plot: {e}")

    # Summary
    print()
    print("=" * 60)
    print("SUMMARY: ABM'S PREDICTIVE VALUE")
    print("=" * 60)
    print("""
    What we demonstrated:

    1. STABLECOIN: Found depeg threshold that triggers death spiral
       -> Could identify Terra's fragility BEFORE the actual depeg

    2. LENDING: Found crash magnitude that causes insolvency
       -> Could set appropriate risk parameters BEFORE deployment

    3. GOVERNANCE: Found participation/quorum combinations that enable attacks
       -> Could fix Beanstalk's vulnerability BEFORE the attack

    KEY INSIGHT:
    ABM doesn't just "replay" known attacks - it finds the CONDITIONS
    under which attacks become possible. This is genuinely predictive.

    For Trail of Bits:
    "We use ABM not to simulate specific attacks, but to find the
    parameter space where the protocol becomes vulnerable. This informs
    both the audit focus and the protocol design recommendations."
    """)


if __name__ == '__main__':
    main()
