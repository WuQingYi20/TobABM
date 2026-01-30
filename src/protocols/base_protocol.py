"""
Base Protocol - Abstract interface for DeFi protocol simulations.

Provides the foundation for simulating various DeFi protocols
with consistent interfaces for ABM agents.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Tuple, List, Optional
from dataclasses import dataclass, field
import numpy as np


@dataclass
class ProtocolState:
    """Snapshot of protocol state at a given time."""
    total_deposits: float = 0.0
    total_borrows: float = 0.0
    total_collateral: float = 0.0
    reserve_factor: float = 0.1
    reserves: float = 0.0
    bad_debt: float = 0.0
    user_positions: Dict[int, Dict] = field(default_factory=dict)


class BaseProtocol(ABC):
    """
    Abstract base class for DeFi protocol simulations.

    Subclasses implement specific protocol mechanics:
    - LendingProtocol (Compound/Aave style)
    - AlgorithmicStablecoin (Terra/UST style)
    - AMM (Uniswap style)
    """

    def __init__(self, initial_liquidity: float = 1000000.0):
        self.state = ProtocolState()
        self.state.total_deposits = initial_liquidity
        self.state.reserves = initial_liquidity * 0.1

        # Protocol parameters (can be adjusted for different scenarios)
        self.liquidation_threshold = 1.25  # 125% collateralization required
        self.liquidation_bonus = 0.05      # 5% bonus for liquidators
        self.max_liquidation_ratio = 0.5   # Can liquidate 50% of debt at once

        # Event log for analysis
        self.event_log: List[Dict] = []

    def log_event(self, event_type: str, data: Dict[str, Any]):
        """Log protocol events for post-simulation analysis."""
        self.event_log.append({
            'type': event_type,
            'data': data,
            'protocol_state': {
                'total_deposits': self.state.total_deposits,
                'total_borrows': self.state.total_borrows,
                'utilization': self.utilization_rate,
            }
        })

    @property
    def utilization_rate(self) -> float:
        """Calculate current utilization rate."""
        if self.state.total_deposits <= 0:
            return 0.0
        return self.state.total_borrows / self.state.total_deposits

    @property
    def available_liquidity(self) -> float:
        """Calculate available liquidity for withdrawals/borrows."""
        return max(0, self.state.total_deposits - self.state.total_borrows)

    def is_solvent(self) -> bool:
        """Check if protocol is solvent."""
        return self.state.bad_debt < self.state.reserves

    @abstractmethod
    def deposit(self, user_id: int, amount: float) -> bool:
        """Deposit assets into the protocol."""
        pass

    @abstractmethod
    def withdraw(self, user_id: int, amount: float) -> Tuple[bool, float]:
        """Withdraw assets from the protocol. Returns (success, actual_amount)."""
        pass

    @abstractmethod
    def borrow(self, user_id: int, amount: float) -> Tuple[bool, float]:
        """Borrow assets from the protocol."""
        pass

    @abstractmethod
    def repay(self, user_id: int, amount: float) -> bool:
        """Repay borrowed assets."""
        pass

    @abstractmethod
    def liquidate(
        self,
        liquidator_id: int,
        borrower_id: int,
        amount: float,
        gas_price: float
    ) -> Tuple[bool, float, int]:
        """
        Liquidate an undercollateralized position.
        Returns (success, profit, gas_used).
        """
        pass

    def get_user_position(self, user_id: int) -> Dict[str, Any]:
        """Get a user's position in the protocol."""
        return self.state.user_positions.get(user_id, {
            'deposits': 0.0,
            'borrows': 0.0,
            'collateral': 0.0,
        })

    def flash_loan(self, amount: float, token: str) -> Tuple[bool, float]:
        """
        Execute a flash loan.
        Returns (success, amount_received).

        Critical for governance attack simulations.
        """
        if amount > self.available_liquidity:
            return False, 0.0

        # Flash loans are typically unrestricted if liquidity exists
        return True, amount

    def repay_flash_loan(self, amount: float, fee: float = 0.0009) -> bool:
        """Repay flash loan with fee (default 0.09% like Aave)."""
        # In simulation, we assume repayment always succeeds if called
        self.state.reserves += amount * fee
        return True

    def get_health_factor(self, user_id: int) -> float:
        """Calculate health factor for a user's position."""
        position = self.get_user_position(user_id)
        if position['borrows'] <= 0:
            return float('inf')
        return position['collateral'] / position['borrows']

    def get_statistics(self) -> Dict[str, Any]:
        """Get protocol statistics for analysis."""
        return {
            'total_deposits': self.state.total_deposits,
            'total_borrows': self.state.total_borrows,
            'utilization_rate': self.utilization_rate,
            'available_liquidity': self.available_liquidity,
            'bad_debt': self.state.bad_debt,
            'reserves': self.state.reserves,
            'is_solvent': self.is_solvent(),
            'num_users': len(self.state.user_positions),
        }
