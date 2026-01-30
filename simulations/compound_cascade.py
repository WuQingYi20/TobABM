"""
Compound Liquidation Cascade Simulation

This simulation models the November 2020 DAI liquidation crisis on Compound,
demonstrating how ABM can detect cascading liquidation risks.

Historical Context:
- DAI price briefly spiked to $1.30 on Coinbase (oracle source)
- This made ETH-collateralized positions appear undercollateralized
- Liquidators rushed to liquidate, causing gas wars
- Many liquidations failed due to high gas, leaving bad debt
- Total losses: ~$89M in questionable liquidations

Key Insight for Trail of Bits:
Fuzzing can verify liquidate() doesn't revert incorrectly, but it CANNOT
detect that:
1. Competitive liquidation creates gas auctions
2. Gas auctions can delay liquidations
3. During rapid price drops, delays cause bad debt accumulation
4. Oracle manipulation can trigger artificial liquidations
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from typing import Dict, Any, List, Tuple
import numpy as np
import matplotlib.pyplot as plt
from dataclasses import dataclass, field

from src.protocols.lending_protocol import LendingProtocol
from src.markets.price_oracle import PriceOracle


@dataclass
class Borrower:
    """Simplified borrower for cascade simulation."""
    id: int
    collateral: float
    debt: float
    liquidation_threshold: float = 1.25

    @property
    def health_factor(self) -> float:
        if self.debt <= 0:
            return float('inf')
        return self.collateral / self.debt

    @property
    def is_liquidatable(self) -> bool:
        return self.health_factor < 1.0


@dataclass
class Liquidator:
    """Liquidator bot with gas bidding strategy."""
    id: int
    capital: float
    gas_budget: float
    min_profit_margin: float = 0.02
    successful_liquidations: int = 0
    failed_liquidations: int = 0
    total_profit: float = 0.0


class CompoundCascadeSimulation:
    """
    Simulates liquidation cascades in lending protocols.

    Demonstrates:
    1. How price drops trigger waves of liquidations
    2. Gas auction dynamics among competing liquidators
    3. How gas wars can delay liquidations and create bad debt
    4. The cascading effect when liquidated collateral is sold
    """

    def __init__(
        self,
        total_collateral: float = 500_000_000,  # $500M TVL
        total_debt: float = 300_000_000,        # $300M borrowed
        num_borrowers: int = 1000,
        num_liquidators: int = 50,
        liquidation_threshold: float = 1.25,
        liquidation_bonus: float = 0.08,         # 8% liquidation incentive
        base_gas_price: float = 50,             # 50 gwei base
    ):
        self.liquidation_threshold = liquidation_threshold
        self.liquidation_bonus = liquidation_bonus
        self.base_gas_price = base_gas_price

        # Create borrowers with varied collateralization
        self.borrowers = self._create_borrowers(
            num_borrowers, total_collateral, total_debt
        )

        # Create liquidators
        self.liquidators = self._create_liquidators(num_liquidators)

        # Oracle
        self.oracle_price = 1.0  # Normalized price
        self.true_price = 1.0

        # Tracking
        self.history = {
            'price': [1.0],
            'gas_price': [base_gas_price],
            'liquidations': [0],
            'bad_debt': [0],
            'total_collateral': [total_collateral],
            'total_debt': [total_debt],
            'liquidatable_positions': [0],
            'avg_health_factor': [self._avg_health_factor()],
        }

        self.bad_debt = 0
        self.total_liquidated = 0
        self.gas_spent = 0

    def _create_borrowers(
        self,
        num_borrowers: int,
        total_collateral: float,
        total_debt: float
    ) -> List[Borrower]:
        """Create borrowers with varied health factors."""
        borrowers = []

        # Distribution of health factors (some close to liquidation)
        # This models the real distribution seen in Compound
        health_factors = np.concatenate([
            np.random.uniform(1.0, 1.3, int(num_borrowers * 0.3)),   # 30% risky
            np.random.uniform(1.3, 1.8, int(num_borrowers * 0.4)),   # 40% moderate
            np.random.uniform(1.8, 3.0, int(num_borrowers * 0.3)),   # 30% safe
        ])
        np.random.shuffle(health_factors)

        # Distribute collateral (power law - some whales)
        collateral_weights = np.random.pareto(1.5, num_borrowers)
        collateral_weights /= collateral_weights.sum()

        for i in range(num_borrowers):
            collateral = total_collateral * collateral_weights[i]
            # Debt determined by target health factor
            debt = collateral / health_factors[i % len(health_factors)]

            borrowers.append(Borrower(
                id=i,
                collateral=collateral,
                debt=debt,
                liquidation_threshold=self.liquidation_threshold,
            ))

        return borrowers

    def _create_liquidators(self, num_liquidators: int) -> List[Liquidator]:
        """Create liquidators with varied capital and strategies."""
        liquidators = []

        for i in range(num_liquidators):
            liquidators.append(Liquidator(
                id=i,
                capital=np.random.lognormal(15, 1),  # Varied capital
                gas_budget=np.random.uniform(10, 100),  # ETH for gas
                min_profit_margin=np.random.uniform(0.01, 0.05),
            ))

        return liquidators

    def _avg_health_factor(self) -> float:
        """Calculate average health factor across all borrowers."""
        factors = [b.health_factor for b in self.borrowers if b.debt > 0]
        return np.mean(factors) if factors else float('inf')

    def apply_price_drop(self, drop_pct: float):
        """
        Apply a collateral price drop.

        This is the trigger for liquidation cascades.
        """
        self.true_price *= (1 - drop_pct)

        # Update all collateral values
        for borrower in self.borrowers:
            borrower.collateral *= (1 - drop_pct)

    def update_oracle(self, lag_blocks: int = 0):
        """
        Update oracle price.

        Oracle lag is critical - liquidators see stale prices
        while true price may have moved further.
        """
        # Simple model: oracle catches up partially each block
        if lag_blocks > 0:
            catch_up = min(1.0, 1.0 / lag_blocks)
            self.oracle_price += (self.true_price - self.oracle_price) * catch_up
        else:
            self.oracle_price = self.true_price

    def get_liquidatable_positions(self) -> List[Borrower]:
        """Find all positions that can be liquidated."""
        return [b for b in self.borrowers if b.is_liquidatable and b.debt > 0]

    def simulate_gas_auction(
        self,
        num_competing: int,
        base_profit: float
    ) -> Tuple[float, bool]:
        """
        Simulate gas auction among competing liquidators.

        Returns (winning_gas_price, success).
        Success can be False if gas price exceeds profitability.
        """
        if num_competing <= 1:
            return self.base_gas_price, True

        # Each competitor bids based on profit margin
        max_profitable_gas = base_profit * 0.5 / 300000 * 1e9  # 50% of profit to gas

        # Competition increases gas prices
        competition_multiplier = 1 + np.log(num_competing) * 0.5
        auction_gas = self.base_gas_price * competition_multiplier

        # Random factor (some liquidators more aggressive)
        auction_gas *= np.random.uniform(1.0, 2.0)

        success = auction_gas <= max_profitable_gas

        return auction_gas, success

    def execute_liquidation(
        self,
        borrower: Borrower,
        liquidator: Liquidator,
        gas_price: float
    ) -> Tuple[bool, float, float]:
        """
        Execute a liquidation.

        Returns (success, profit, gas_cost).
        """
        if not borrower.is_liquidatable:
            return False, 0, 0

        # Calculate liquidation amount (up to 50% of debt)
        liquidation_amount = min(borrower.debt * 0.5, borrower.debt)

        # Calculate collateral to seize
        collateral_to_seize = liquidation_amount * (1 + self.liquidation_bonus)

        # Check if enough collateral
        if collateral_to_seize > borrower.collateral:
            # Bad debt scenario!
            collateral_to_seize = borrower.collateral
            actual_liquidation = collateral_to_seize / (1 + self.liquidation_bonus)
            bad_debt = borrower.debt - actual_liquidation
            self.bad_debt += bad_debt
            borrower.debt = 0
            borrower.collateral = 0
        else:
            borrower.debt -= liquidation_amount
            borrower.collateral -= collateral_to_seize
            bad_debt = 0

        # Calculate profit
        profit = collateral_to_seize * self.liquidation_bonus

        # Gas cost
        gas_cost = gas_price * 300000 / 1e9  # ~300k gas for liquidation

        net_profit = profit - gas_cost

        if net_profit > 0:
            liquidator.successful_liquidations += 1
            liquidator.total_profit += net_profit
        else:
            liquidator.failed_liquidations += 1

        self.total_liquidated += liquidation_amount
        self.gas_spent += gas_cost

        return True, net_profit, gas_cost

    def run_step(self, step: int, price_drop: float = 0) -> Dict[str, float]:
        """Run one simulation step."""

        # Apply any price drop
        if price_drop > 0:
            self.apply_price_drop(price_drop)

        # Update oracle with some lag
        self.update_oracle(lag_blocks=2)

        # Find liquidatable positions
        liquidatable = self.get_liquidatable_positions()

        # Liquidators compete
        step_liquidations = 0
        step_bad_debt = 0
        current_gas = self.base_gas_price

        for borrower in liquidatable:
            if borrower.debt <= 0:
                continue

            # How many liquidators compete for this?
            profit_potential = borrower.debt * 0.5 * self.liquidation_bonus
            num_competing = sum(
                1 for l in self.liquidators
                if profit_potential > l.min_profit_margin * borrower.debt * 0.5
            )

            if num_competing == 0:
                # No liquidator interested - bad debt accumulates
                continue

            # Gas auction
            gas_price, auction_success = self.simulate_gas_auction(
                num_competing, profit_potential
            )
            current_gas = max(current_gas, gas_price)

            if not auction_success:
                # Gas too high, liquidation delayed
                continue

            # Winner executes liquidation
            winner = np.random.choice([l for l in self.liquidators
                                       if profit_potential > l.min_profit_margin * borrower.debt * 0.5])

            success, profit, gas_cost = self.execute_liquidation(
                borrower, winner, gas_price
            )

            if success:
                step_liquidations += 1

        # Record history
        total_collateral = sum(b.collateral for b in self.borrowers)
        total_debt = sum(b.debt for b in self.borrowers)

        self.history['price'].append(self.true_price)
        self.history['gas_price'].append(current_gas)
        self.history['liquidations'].append(step_liquidations)
        self.history['bad_debt'].append(self.bad_debt)
        self.history['total_collateral'].append(total_collateral)
        self.history['total_debt'].append(total_debt)
        self.history['liquidatable_positions'].append(len(self.get_liquidatable_positions()))
        self.history['avg_health_factor'].append(self._avg_health_factor())

        return {
            'price': self.true_price,
            'gas_price': current_gas,
            'liquidations': step_liquidations,
            'bad_debt': self.bad_debt,
            'liquidatable': len(self.get_liquidatable_positions()),
        }

    def run_crash_scenario(
        self,
        crash_magnitude: float = 0.30,
        crash_duration: int = 10,
        total_steps: int = 100
    ) -> Dict[str, Any]:
        """
        Run a market crash scenario.

        crash_magnitude: Total price drop (0.30 = 30%)
        crash_duration: Steps over which crash occurs
        """
        print("=" * 60)
        print("COMPOUND LIQUIDATION CASCADE SIMULATION")
        print("=" * 60)
        print()
        print(f"Initial state:")
        print(f"  Total Collateral: ${sum(b.collateral for b in self.borrowers)/1e6:.1f}M")
        print(f"  Total Debt: ${sum(b.debt for b in self.borrowers)/1e6:.1f}M")
        print(f"  Avg Health Factor: {self._avg_health_factor():.2f}")
        print(f"  Liquidatable: {len(self.get_liquidatable_positions())}")
        print()
        print(f"Simulating {crash_magnitude*100:.0f}% crash over {crash_duration} blocks...")
        print()

        step_drop = crash_magnitude / crash_duration

        for step in range(total_steps):
            # Apply gradual crash
            if step < crash_duration:
                price_drop = step_drop
            else:
                price_drop = 0

            result = self.run_step(step, price_drop)

            # Print progress
            if step % 10 == 0 or result['liquidations'] > 0:
                print(f"Block {step:3d}: Price=${result['price']:.3f}, "
                      f"Gas={result['gas_price']:.0f}gwei, "
                      f"Liquidations={result['liquidations']}, "
                      f"Bad Debt=${result['bad_debt']/1e6:.2f}M")

        return self._generate_report()

    def _generate_report(self) -> Dict[str, Any]:
        """Generate analysis report."""
        initial_collateral = self.history['total_collateral'][0]
        final_collateral = self.history['total_collateral'][-1]
        initial_debt = self.history['total_debt'][0]
        final_debt = self.history['total_debt'][-1]

        total_liquidations = sum(self.history['liquidations'])
        peak_gas = max(self.history['gas_price'])
        peak_liquidatable = max(self.history['liquidatable_positions'])

        report = {
            'total_liquidations': total_liquidations,
            'total_liquidated_value': self.total_liquidated,
            'bad_debt_accumulated': self.bad_debt,
            'bad_debt_pct': self.bad_debt / initial_debt * 100 if initial_debt > 0 else 0,
            'peak_gas_price': peak_gas,
            'peak_liquidatable_positions': peak_liquidatable,
            'gas_spent_eth': self.gas_spent,
            'collateral_remaining': final_collateral,
            'debt_remaining': final_debt,
            'price_drop_total': (1 - self.history['price'][-1]) * 100,
            'liquidator_stats': self._get_liquidator_stats(),
        }

        print()
        print("=" * 60)
        print("SIMULATION RESULTS")
        print("=" * 60)
        print(f"Total Liquidations: {report['total_liquidations']}")
        print(f"Total Liquidated Value: ${report['total_liquidated_value']/1e6:.2f}M")
        print(f"Bad Debt Accumulated: ${report['bad_debt_accumulated']/1e6:.2f}M ({report['bad_debt_pct']:.2f}%)")
        print(f"Peak Gas Price: {report['peak_gas_price']:.0f} gwei")
        print(f"Peak Liquidatable Positions: {report['peak_liquidatable_positions']}")
        print()
        print("LIQUIDATOR ANALYSIS:")
        stats = report['liquidator_stats']
        print(f"  Successful Liquidations: {stats['total_successful']}")
        print(f"  Failed Liquidations: {stats['total_failed']}")
        print(f"  Total Profit: ${stats['total_profit']/1e6:.2f}M")
        print(f"  Success Rate: {stats['success_rate']*100:.1f}%")
        print()
        print("KEY INSIGHT: Static analysis cannot detect that gas auctions")
        print("during rapid price drops create a window where liquidations fail,")
        print("allowing bad debt to accumulate. ABM reveals this emergent risk.")

        return report

    def _get_liquidator_stats(self) -> Dict[str, float]:
        """Aggregate liquidator statistics."""
        total_successful = sum(l.successful_liquidations for l in self.liquidators)
        total_failed = sum(l.failed_liquidations for l in self.liquidators)
        total_profit = sum(l.total_profit for l in self.liquidators)

        return {
            'total_successful': total_successful,
            'total_failed': total_failed,
            'total_profit': total_profit,
            'success_rate': total_successful / max(1, total_successful + total_failed),
        }

    def plot_results(self, save_path=None):
        """Visualize the liquidation cascade."""
        fig, axes = plt.subplots(2, 2, figsize=(14, 10))

        # Price and Gas
        ax1 = axes[0, 0]
        ax1.plot(self.history['price'], 'b-', label='Collateral Price', linewidth=2)
        ax1.set_ylabel('Price', color='b')
        ax1.tick_params(axis='y', labelcolor='b')
        ax1_twin = ax1.twinx()
        ax1_twin.plot(self.history['gas_price'], 'r-', label='Gas Price', alpha=0.7)
        ax1_twin.set_ylabel('Gas (gwei)', color='r')
        ax1_twin.tick_params(axis='y', labelcolor='r')
        ax1.set_xlabel('Block')
        ax1.set_title('Price Drop and Gas Spike')
        ax1.grid(True, alpha=0.3)

        # Liquidations and Bad Debt
        ax2 = axes[0, 1]
        ax2.bar(range(len(self.history['liquidations'])),
                self.history['liquidations'], alpha=0.7, label='Liquidations')
        ax2.set_ylabel('Liquidations per Block')
        ax2_twin = ax2.twinx()
        ax2_twin.plot(np.array(self.history['bad_debt'])/1e6, 'r-', linewidth=2, label='Bad Debt')
        ax2_twin.set_ylabel('Bad Debt ($M)', color='r')
        ax2.set_xlabel('Block')
        ax2.set_title('Liquidations and Bad Debt')
        ax2.grid(True, alpha=0.3)

        # Protocol Health
        ax3 = axes[1, 0]
        ax3.plot(np.array(self.history['total_collateral'])/1e6, 'g-', label='Collateral')
        ax3.plot(np.array(self.history['total_debt'])/1e6, 'r-', label='Debt')
        ax3.set_xlabel('Block')
        ax3.set_ylabel('Value ($M)')
        ax3.set_title('Protocol TVL')
        ax3.legend()
        ax3.grid(True, alpha=0.3)

        # Health Factor Distribution
        ax4 = axes[1, 1]
        ax4.plot(self.history['avg_health_factor'], 'purple', linewidth=2)
        ax4.axhline(y=1.25, color='orange', linestyle='--', label='Liquidation Threshold')
        ax4.axhline(y=1.0, color='r', linestyle='--', label='Underwater')
        ax4.set_xlabel('Block')
        ax4.set_ylabel('Average Health Factor')
        ax4.set_title('System Health')
        ax4.legend()
        ax4.grid(True, alpha=0.3)

        plt.tight_layout()

        if save_path:
            plt.savefig(save_path, dpi=150, bbox_inches='tight')
            print(f"\nPlot saved to {save_path}")
        else:
            plt.show()


def main():
    """Run the Compound cascade simulation."""
    sim = CompoundCascadeSimulation(
        total_collateral=500_000_000,
        total_debt=300_000_000,
        num_borrowers=1000,
        num_liquidators=50,
    )

    results = sim.run_crash_scenario(
        crash_magnitude=0.35,  # 35% crash
        crash_duration=10,     # Over 10 blocks
        total_steps=100,
    )

    try:
        sim.plot_results(save_path='results/compound_cascade.png')
    except Exception as e:
        print(f"Could not save plot: {e}")

    return results


if __name__ == '__main__':
    main()
