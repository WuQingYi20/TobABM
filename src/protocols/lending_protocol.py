"""
Lending Protocol - Simulates Compound/Aave style lending markets.

This is the primary protocol for demonstrating:
- Liquidation cascade risks
- Bank run dynamics
- Interest rate model attacks
"""

from typing import Dict, Any, Tuple, List
import numpy as np
from .base_protocol import BaseProtocol, ProtocolState


class LendingProtocol(BaseProtocol):
    """
    Simulates a Compound/Aave style lending protocol.

    Key mechanics modeled:
    - Variable interest rates based on utilization
    - Collateralization requirements
    - Liquidation mechanics with bonus
    - Reserve accumulation
    """

    def __init__(
        self,
        initial_liquidity: float = 1000000.0,
        base_rate: float = 0.02,
        slope1: float = 0.04,
        slope2: float = 0.75,
        optimal_utilization: float = 0.8
    ):
        super().__init__(initial_liquidity)

        # Interest rate model parameters (like Compound's Jump Rate Model)
        self.base_rate = base_rate
        self.slope1 = slope1
        self.slope2 = slope2
        self.optimal_utilization = optimal_utilization

        # Liquidation parameters
        self.liquidation_threshold = 1.25
        self.liquidation_bonus = 0.05
        self.max_liquidation_ratio = 0.5

        # Track liquidation queue for MEV simulation
        self.pending_liquidations: List[Dict] = []
        self.executed_liquidations: List[Dict] = []

    def get_borrow_rate(self) -> float:
        """
        Calculate current borrow rate based on utilization.
        Uses a jump rate model similar to Compound.
        """
        util = self.utilization_rate

        if util <= self.optimal_utilization:
            return self.base_rate + (util / self.optimal_utilization) * self.slope1
        else:
            excess = util - self.optimal_utilization
            return (self.base_rate + self.slope1 +
                    (excess / (1 - self.optimal_utilization)) * self.slope2)

    def get_supply_rate(self) -> float:
        """Calculate current supply rate."""
        borrow_rate = self.get_borrow_rate()
        return borrow_rate * self.utilization_rate * (1 - self.state.reserve_factor)

    def deposit(self, user_id: int, amount: float) -> bool:
        """Deposit assets into the lending pool."""
        if amount <= 0:
            return False

        # Initialize user position if needed
        if user_id not in self.state.user_positions:
            self.state.user_positions[user_id] = {
                'deposits': 0.0,
                'borrows': 0.0,
                'collateral': 0.0,
            }

        self.state.user_positions[user_id]['deposits'] += amount
        self.state.user_positions[user_id]['collateral'] += amount
        self.state.total_deposits += amount
        self.state.total_collateral += amount

        self.log_event('deposit', {
            'user_id': user_id,
            'amount': amount,
        })

        return True

    def withdraw(self, user_id: int, amount: float) -> Tuple[bool, float]:
        """
        Withdraw assets from the lending pool.

        Critical for bank run simulation:
        - May fail if insufficient liquidity
        - May return less than requested
        """
        position = self.state.user_positions.get(user_id)
        if not position:
            return False, 0.0

        # Check user has enough deposits
        available_to_withdraw = position['deposits']

        # Check if withdrawal would make position undercollateralized
        if position['borrows'] > 0:
            min_collateral = position['borrows'] * self.liquidation_threshold
            available_to_withdraw = max(0, position['collateral'] - min_collateral)

        # Check protocol liquidity
        protocol_liquidity = self.available_liquidity

        # Actual withdrawal is minimum of all constraints
        actual_amount = min(amount, available_to_withdraw, protocol_liquidity)

        if actual_amount <= 0:
            self.log_event('withdrawal_failed', {
                'user_id': user_id,
                'requested': amount,
                'available_user': available_to_withdraw,
                'available_protocol': protocol_liquidity,
            })
            return False, 0.0

        # Execute withdrawal
        position['deposits'] -= actual_amount
        position['collateral'] -= actual_amount
        self.state.total_deposits -= actual_amount
        self.state.total_collateral -= actual_amount

        self.log_event('withdrawal', {
            'user_id': user_id,
            'requested': amount,
            'actual': actual_amount,
            'partial': actual_amount < amount,
        })

        return True, actual_amount

    def borrow(self, user_id: int, amount: float) -> Tuple[bool, float]:
        """Borrow assets against collateral."""
        position = self.state.user_positions.get(user_id)
        if not position:
            return False, 0.0

        # Check collateralization
        current_debt = position['borrows']
        new_debt = current_debt + amount
        required_collateral = new_debt * self.liquidation_threshold

        if position['collateral'] < required_collateral:
            return False, 0.0

        # Check protocol liquidity
        if amount > self.available_liquidity:
            return False, 0.0

        # Execute borrow
        position['borrows'] += amount
        self.state.total_borrows += amount

        self.log_event('borrow', {
            'user_id': user_id,
            'amount': amount,
            'new_health_factor': position['collateral'] / position['borrows'],
        })

        return True, amount

    def repay(self, user_id: int, amount: float) -> bool:
        """Repay borrowed assets."""
        position = self.state.user_positions.get(user_id)
        if not position or position['borrows'] <= 0:
            return False

        repay_amount = min(amount, position['borrows'])

        position['borrows'] -= repay_amount
        self.state.total_borrows -= repay_amount

        self.log_event('repay', {
            'user_id': user_id,
            'amount': repay_amount,
        })

        return True

    def add_collateral(self, user_id: int, amount: float) -> bool:
        """Add collateral to existing position."""
        position = self.state.user_positions.get(user_id)
        if not position:
            return False

        position['collateral'] += amount
        position['deposits'] += amount
        self.state.total_deposits += amount
        self.state.total_collateral += amount

        return True

    def liquidate(
        self,
        liquidator_id: int,
        borrower_id: int,
        amount: float,
        gas_price: float
    ) -> Tuple[bool, float, int]:
        """
        Liquidate an undercollateralized position.

        Returns:
        - success: Whether liquidation was executed
        - profit: Liquidation bonus earned
        - gas_used: Gas units consumed
        """
        GAS_UNITS = 300000  # Approximate gas for liquidation

        borrower_position = self.state.user_positions.get(borrower_id)
        if not borrower_position:
            return False, 0.0, GAS_UNITS // 10  # Failed early, less gas

        # Check if position is liquidatable
        health_factor = self.get_health_factor(borrower_id)
        if health_factor >= 1.0:
            return False, 0.0, GAS_UNITS // 10

        # Calculate liquidation amount
        max_liquidatable = borrower_position['borrows'] * self.max_liquidation_ratio
        liquidation_amount = min(amount, max_liquidatable)

        # Check liquidator has funds (in real simulation, would check)
        # Calculate collateral to seize
        collateral_to_seize = liquidation_amount * (1 + self.liquidation_bonus)

        if collateral_to_seize > borrower_position['collateral']:
            # Partial liquidation - take all remaining collateral
            collateral_to_seize = borrower_position['collateral']
            liquidation_amount = collateral_to_seize / (1 + self.liquidation_bonus)

        # Execute liquidation
        borrower_position['borrows'] -= liquidation_amount
        borrower_position['collateral'] -= collateral_to_seize
        self.state.total_borrows -= liquidation_amount
        self.state.total_collateral -= collateral_to_seize

        # Calculate profit
        profit = collateral_to_seize - liquidation_amount

        # Check for bad debt
        if borrower_position['borrows'] > 0 and borrower_position['collateral'] <= 0:
            # Bad debt! Borrower is underwater
            bad_debt = borrower_position['borrows']
            self.state.bad_debt += bad_debt
            borrower_position['borrows'] = 0

            self.log_event('bad_debt', {
                'borrower_id': borrower_id,
                'amount': bad_debt,
            })

        self.log_event('liquidation', {
            'liquidator_id': liquidator_id,
            'borrower_id': borrower_id,
            'amount': liquidation_amount,
            'collateral_seized': collateral_to_seize,
            'profit': profit,
            'gas_price': gas_price,
        })

        self.executed_liquidations.append({
            'liquidator_id': liquidator_id,
            'borrower_id': borrower_id,
            'amount': liquidation_amount,
            'profit': profit,
        })

        return True, profit, GAS_UNITS

    def get_liquidatable_positions(self) -> List[Dict[str, Any]]:
        """Get all positions that can be liquidated."""
        liquidatable = []

        for user_id, position in self.state.user_positions.items():
            if position['borrows'] > 0:
                health = position['collateral'] / position['borrows']
                if health < 1.0:
                    liquidatable.append({
                        'user_id': user_id,
                        'debt': position['borrows'],
                        'collateral': position['collateral'],
                        'health_factor': health,
                    })

        return liquidatable

    def apply_interest(self, time_delta: float = 1/365):
        """
        Apply interest accrual for a time period.
        time_delta is fraction of year (1/365 for daily).
        """
        borrow_rate = self.get_borrow_rate()

        for user_id, position in self.state.user_positions.items():
            if position['borrows'] > 0:
                interest = position['borrows'] * borrow_rate * time_delta
                position['borrows'] += interest
                self.state.total_borrows += interest

                # Add to reserves
                reserve_share = interest * self.state.reserve_factor
                self.state.reserves += reserve_share

    def simulate_price_drop(self, drop_percentage: float):
        """
        Simulate a collateral price drop.
        This reduces collateral value across all positions.

        Critical for cascade testing.
        """
        multiplier = 1 - drop_percentage

        for user_id, position in self.state.user_positions.items():
            position['collateral'] *= multiplier

        self.state.total_collateral *= multiplier

        self.log_event('price_drop', {
            'percentage': drop_percentage,
            'new_total_collateral': self.state.total_collateral,
        })
