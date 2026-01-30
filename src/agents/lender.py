"""
Lender Agent - Models liquidity providers in lending protocols.

Key behaviors modeled:
- Yield-seeking behavior
- Withdrawal triggers (bank run dynamics)
- Risk assessment of protocol health
"""

from typing import Dict, Any
import numpy as np
from .base_agent import BaseEconomicAgent, RiskProfile


class LenderAgent(BaseEconomicAgent):
    """
    Represents a liquidity provider/depositor in a DeFi protocol.

    Critical for detecting:
    - Bank run / liquidity crisis scenarios
    - TVL concentration risks
    - Yield farming incentive attacks
    """

    def __init__(
        self,
        unique_id: int,
        model,
        risk_profile: RiskProfile = RiskProfile.RISK_NEUTRAL,
        min_acceptable_apy: float = 0.03,
        **kwargs
    ):
        super().__init__(unique_id, model, risk_profile, **kwargs)
        self.min_acceptable_apy = min_acceptable_apy
        self.loyalty_factor = np.random.uniform(0.3, 0.9)  # How sticky is the deposit

    def _rational_decision(self, market_info: Dict[str, Any], panic_level: float) -> str:
        """
        Lender-specific decision making.

        This models the CRITICAL bank run dynamics:
        - Early withdrawers get full value
        - Late withdrawers may face liquidity constraints
        - Creates first-mover advantage that can trigger cascades
        """
        current_apy = market_info.get('deposit_apy', 0.05)
        utilization = market_info.get('utilization_rate', 0.5)
        protocol_health = market_info.get('protocol_tvl_change', 0)

        # Calculate "stay" vs "leave" expected values
        stay_value = self._calculate_stay_value(current_apy, market_info)
        leave_value = self._calculate_leave_value(market_info)

        # Factor in panic and herd behavior
        effective_leave_value = leave_value * (1 + panic_level * 0.5)

        # The critical bank run condition:
        # When enough agents calculate leave > stay, cascade begins
        if effective_leave_value > stay_value * self.loyalty_factor:
            return 'withdraw'

        # If very high APY and low panic, deposit more
        if current_apy > self.min_acceptable_apy * 2 and panic_level < 0.2:
            if self.portfolio.cash > 1000:
                return 'deposit'

        return 'hold'

    def _calculate_stay_value(self, apy: float, market_info: Dict[str, Any]) -> float:
        """
        Expected value of keeping deposits in protocol.

        Considers:
        - Current APY
        - Protocol solvency risk
        - Opportunity cost
        """
        base_value = self.portfolio.collateral * (1 + apy)

        # Discount for protocol risk
        utilization = market_info.get('utilization_rate', 0.5)
        if utilization > 0.9:
            # High utilization = liquidity risk
            risk_discount = 0.1 * (utilization - 0.9) / 0.1
            base_value *= (1 - risk_discount)

        # Discount for price risk of collateral
        volatility = market_info.get('volatility', 0.1)
        base_value *= (1 - volatility * 0.5)

        return base_value

    def _calculate_leave_value(self, market_info: Dict[str, Any]) -> float:
        """
        Expected value of withdrawing now.

        Critical insight: This creates the game-theoretic
        incentive for bank runs when withdrawal is expected
        to be harder later.
        """
        # Base case: get your deposit back
        base_value = self.portfolio.collateral

        # Withdrawal friction (gas, slippage, queue)
        gas_cost = market_info.get('gas_price', 50) * 150000 / 1e9
        queue_size = market_info.get('withdrawal_queue_size', 0)

        # KEY: If queue is building, better to leave early
        queue_penalty = 0.0
        if queue_size > 0:
            # First-mover advantage modeling
            my_position_in_queue = queue_size * np.random.random()
            if my_position_in_queue / max(1, market_info['total_tvl']) > 0.1:
                queue_penalty = 0.05  # May not get full withdrawal

        # Alternative yield opportunity
        alternative_yield = 0.02  # Risk-free rate approximation

        return base_value * (1 - queue_penalty) - gas_cost

    def calculate_withdrawal_amount(self, market_info: Dict[str, Any]) -> float:
        """
        How much to withdraw. Models partial vs full withdrawal.
        """
        panic = self.calculate_panic_level(market_info)

        if panic > 0.8:
            return self.portfolio.collateral  # Full withdrawal
        elif panic > 0.5:
            return self.portfolio.collateral * 0.7
        else:
            return self.portfolio.collateral * 0.3

    def execute_action(self, action: str, market_info: Dict[str, Any]) -> float:
        """Execute lender-specific actions."""
        protocol = self.model.protocol
        reward = 0.0

        if action == 'withdraw':
            amount = self.calculate_withdrawal_amount(market_info)
            success, actual = protocol.withdraw(self.unique_id, amount)

            if success:
                self.portfolio.collateral -= actual
                self.portfolio.cash += actual
                # Reward is positive if we avoided a loss
                protocol_survived = self.model.protocol.is_solvent()
                if not protocol_survived:
                    reward = actual * 0.1  # Dodged a bullet
                else:
                    reward = -actual * 0.01  # Opportunity cost
            else:
                # CRITICAL: Failed withdrawal in bank run
                reward = -self.portfolio.collateral * 0.2
                self.memory.panic_events_witnessed += 1

        elif action == 'deposit':
            amount = min(self.portfolio.cash * 0.5, self.portfolio.cash - 1000)
            if amount > 0:
                success = protocol.deposit(self.unique_id, amount)
                if success:
                    self.portfolio.cash -= amount
                    self.portfolio.collateral += amount
                    reward = amount * market_info.get('deposit_apy', 0.05)

        else:
            reward = super().execute_action(action, market_info)

        self.memory.update(market_info['current_price'], action, reward)
        return reward
