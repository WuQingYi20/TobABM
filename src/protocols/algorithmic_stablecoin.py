"""
Algorithmic Stablecoin Protocol - Simulates Terra/UST style mechanisms.

This is the KEY demonstration of ABM value for Trail of Bits:
The Terra collapse was a classic example of an emergent systemic risk
that NO static analysis tool could have detected, but ABM could model
the death spiral dynamics.
"""

from typing import Dict, Any, Tuple, List
from dataclasses import dataclass
import numpy as np
from .base_protocol import BaseProtocol


@dataclass
class StablecoinState:
    """State of the algorithmic stablecoin system."""
    stablecoin_supply: float = 0.0       # UST equivalent
    reserve_token_supply: float = 0.0    # LUNA equivalent
    reserve_token_price: float = 100.0   # Market price
    stablecoin_price: float = 1.0        # Should be $1
    anchor_rate: float = 0.20            # 20% APY (like Anchor)
    anchor_deposits: float = 0.0
    redemption_queue: List[Dict] = None

    def __post_init__(self):
        if self.redemption_queue is None:
            self.redemption_queue = []


class AlgorithmicStablecoin(BaseProtocol):
    """
    Simulates Terra/UST algorithmic stablecoin mechanics.

    The death spiral mechanism:
    1. Stablecoin depegs below $1
    2. Arbitrageurs burn stablecoin for $1 of reserve token
    3. This mints new reserve tokens, diluting supply
    4. Reserve token price drops
    5. Confidence drops, more stablecoin redemptions
    6. Feedback loop accelerates until collapse

    This is EXACTLY what ABM is designed to detect.
    """

    def __init__(
        self,
        initial_stablecoin_supply: float = 10000000.0,
        initial_reserve_supply: float = 1000000.0,
        initial_reserve_price: float = 100.0,
        anchor_rate: float = 0.20,
    ):
        super().__init__()

        self.stable_state = StablecoinState(
            stablecoin_supply=initial_stablecoin_supply,
            reserve_token_supply=initial_reserve_supply,
            reserve_token_price=initial_reserve_price,
            anchor_rate=anchor_rate,
        )

        # Death spiral parameters
        self.min_reserve_price = 0.01
        self.redemption_limit_per_block = initial_stablecoin_supply * 0.02  # 2% per block
        self.confidence_decay_rate = 0.1

        # Track for analysis
        self.price_history = []
        self.redemption_history = []
        self.death_spiral_triggered = False

    @property
    def reserve_market_cap(self) -> float:
        """Total market cap of reserve token."""
        return self.stable_state.reserve_token_supply * self.stable_state.reserve_token_price

    @property
    def collateralization_ratio(self) -> float:
        """How much reserve backs each stablecoin."""
        if self.stable_state.stablecoin_supply <= 0:
            return float('inf')
        return self.reserve_market_cap / self.stable_state.stablecoin_supply

    def mint_stablecoin(self, user_id: int, reserve_amount: float) -> Tuple[bool, float]:
        """
        Mint stablecoin by burning reserve tokens.

        User provides reserve tokens worth $X, receives X stablecoins.
        """
        if reserve_amount <= 0:
            return False, 0.0

        # Calculate stablecoin to mint based on reserve value
        reserve_value = reserve_amount * self.stable_state.reserve_token_price
        stablecoin_amount = reserve_value / self.stable_state.stablecoin_price

        # Burn reserve tokens
        self.stable_state.reserve_token_supply -= reserve_amount

        # Mint stablecoins
        self.stable_state.stablecoin_supply += stablecoin_amount

        self.log_event('mint', {
            'user_id': user_id,
            'reserve_burned': reserve_amount,
            'stablecoin_minted': stablecoin_amount,
        })

        return True, stablecoin_amount

    def redeem_stablecoin(self, user_id: int, stablecoin_amount: float) -> Tuple[bool, float]:
        """
        Redeem stablecoin for reserve tokens.

        THIS IS THE CRITICAL DEATH SPIRAL MECHANISM:
        - User burns stablecoin
        - Protocol mints $1 worth of reserve token
        - If reserve price is falling, more tokens minted
        - This dilutes existing holders, price drops further
        """
        if stablecoin_amount <= 0:
            return False, 0.0

        # Check redemption limit
        if stablecoin_amount > self.redemption_limit_per_block:
            stablecoin_amount = self.redemption_limit_per_block

        # Calculate reserve tokens to mint
        # User should receive $1 of reserve per stablecoin
        dollar_value = stablecoin_amount * 1.0  # Target $1 per stablecoin
        reserve_to_mint = dollar_value / max(self.stable_state.reserve_token_price, self.min_reserve_price)

        # Burn stablecoin
        self.stable_state.stablecoin_supply -= stablecoin_amount

        # Mint reserve tokens (THIS CAUSES DILUTION)
        self.stable_state.reserve_token_supply += reserve_to_mint

        # Price impact from new supply
        self._apply_supply_dilution(reserve_to_mint)

        self.log_event('redeem', {
            'user_id': user_id,
            'stablecoin_burned': stablecoin_amount,
            'reserve_minted': reserve_to_mint,
            'reserve_price_after': self.stable_state.reserve_token_price,
        })

        self.redemption_history.append({
            'amount': stablecoin_amount,
            'reserve_minted': reserve_to_mint,
        })

        return True, reserve_to_mint

    def _apply_supply_dilution(self, new_tokens: float):
        """
        Model price impact from token dilution.

        Simple model: price drops proportionally to supply increase.
        Real model would use bonding curve or market depth.
        """
        supply_increase = new_tokens / self.stable_state.reserve_token_supply
        price_impact = supply_increase * 0.5  # 50% of supply increase impacts price

        self.stable_state.reserve_token_price *= (1 - price_impact)
        self.stable_state.reserve_token_price = max(
            self.stable_state.reserve_token_price,
            self.min_reserve_price
        )

    def deposit_to_anchor(self, user_id: int, amount: float) -> bool:
        """
        Deposit stablecoin to Anchor-like yield protocol.

        The high yield creates artificial demand for stablecoin,
        which masks fundamental instability.
        """
        self.stable_state.anchor_deposits += amount

        self.log_event('anchor_deposit', {
            'user_id': user_id,
            'amount': amount,
        })

        return True

    def withdraw_from_anchor(self, user_id: int, amount: float) -> Tuple[bool, float]:
        """
        Withdraw from Anchor-like protocol.

        Mass withdrawals can trigger death spiral by:
        1. Reducing stablecoin demand
        2. Creating sell pressure
        3. Triggering redemptions
        """
        actual_amount = min(amount, self.stable_state.anchor_deposits)

        if actual_amount <= 0:
            return False, 0.0

        self.stable_state.anchor_deposits -= actual_amount

        self.log_event('anchor_withdraw', {
            'user_id': user_id,
            'amount': actual_amount,
        })

        return True, actual_amount

    def update_stablecoin_price(self, market_sentiment: float = 1.0):
        """
        Update stablecoin price based on market conditions.

        market_sentiment: 1.0 = normal, <1.0 = fear, >1.0 = greed

        The price deviation from $1 triggers the death spiral.
        """
        # Base price influenced by collateralization
        collat_ratio = self.collateralization_ratio

        if collat_ratio < 1.0:
            # Undercollateralized - should depeg
            base_price = collat_ratio
        else:
            base_price = 1.0

        # Sentiment modifier
        sentiment_impact = (market_sentiment - 1.0) * 0.1
        new_price = base_price * (1 + sentiment_impact)

        # Add some noise
        noise = np.random.normal(0, 0.005)
        new_price = max(0.01, new_price + noise)

        self.stable_state.stablecoin_price = new_price
        self.price_history.append(new_price)

        # Check for death spiral trigger
        if new_price < 0.95 and not self.death_spiral_triggered:
            self.death_spiral_triggered = True
            self.log_event('death_spiral_triggered', {
                'price': new_price,
                'collat_ratio': collat_ratio,
            })

    def simulate_bank_run(self, panic_level: float) -> Dict[str, Any]:
        """
        Simulate a bank run scenario.

        Returns statistics about the run and whether
        the protocol survived.
        """
        initial_supply = self.stable_state.stablecoin_supply
        initial_reserve_price = self.stable_state.reserve_token_price

        # Simulate multiple rounds of redemption
        rounds = 0
        while panic_level > 0.1 and self.stable_state.stablecoin_supply > initial_supply * 0.1:
            # Calculate redemption demand based on panic
            redemption_demand = self.stable_state.stablecoin_supply * panic_level * 0.1

            # Execute redemptions
            success, _ = self.redeem_stablecoin(-1, redemption_demand)

            # Update prices
            market_sentiment = 1 - panic_level * 0.5
            self.update_stablecoin_price(market_sentiment)

            # Panic feedback loop
            if self.stable_state.stablecoin_price < 0.9:
                panic_level = min(1.0, panic_level * 1.2)  # Panic increases
            else:
                panic_level *= 0.9  # Panic decreases

            rounds += 1
            if rounds > 100:
                break

        return {
            'initial_supply': initial_supply,
            'final_supply': self.stable_state.stablecoin_supply,
            'supply_burned': initial_supply - self.stable_state.stablecoin_supply,
            'initial_reserve_price': initial_reserve_price,
            'final_reserve_price': self.stable_state.reserve_token_price,
            'reserve_price_drop': (initial_reserve_price - self.stable_state.reserve_token_price) / initial_reserve_price,
            'final_stablecoin_price': self.stable_state.stablecoin_price,
            'death_spiral': self.death_spiral_triggered,
            'rounds': rounds,
        }

    # Implement abstract methods from BaseProtocol
    def deposit(self, user_id: int, amount: float) -> bool:
        return self.deposit_to_anchor(user_id, amount)

    def withdraw(self, user_id: int, amount: float) -> Tuple[bool, float]:
        return self.withdraw_from_anchor(user_id, amount)

    def borrow(self, user_id: int, amount: float) -> Tuple[bool, float]:
        # Algorithmic stablecoin doesn't have traditional borrowing
        return False, 0.0

    def repay(self, user_id: int, amount: float) -> bool:
        return False

    def liquidate(self, liquidator_id: int, borrower_id: int,
                  amount: float, gas_price: float) -> Tuple[bool, float, int]:
        # No traditional liquidations
        return False, 0.0, 0

    def get_statistics(self) -> Dict[str, Any]:
        """Get protocol statistics."""
        return {
            'stablecoin_supply': self.stable_state.stablecoin_supply,
            'stablecoin_price': self.stable_state.stablecoin_price,
            'reserve_supply': self.stable_state.reserve_token_supply,
            'reserve_price': self.stable_state.reserve_token_price,
            'reserve_market_cap': self.reserve_market_cap,
            'collateralization_ratio': self.collateralization_ratio,
            'anchor_deposits': self.stable_state.anchor_deposits,
            'death_spiral_triggered': self.death_spiral_triggered,
            'price_history': self.price_history[-10:] if self.price_history else [],
        }
