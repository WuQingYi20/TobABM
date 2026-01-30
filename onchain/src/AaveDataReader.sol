// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * @title AaveDataReader
 * @notice Read real-time risk data from Aave V3 for ABM analysis
 * @dev This contract interfaces with Aave's Pool and Oracle contracts
 *      to extract data needed for liquidation cascade modeling
 */

// Aave V3 Pool interface (subset)
interface IPool {
    struct ReserveData {
        uint256 configuration;
        uint128 liquidityIndex;
        uint128 currentLiquidityRate;
        uint128 variableBorrowIndex;
        uint128 currentVariableBorrowRate;
        uint128 currentStableBorrowRate;
        uint40 lastUpdateTimestamp;
        uint16 id;
        address aTokenAddress;
        address stableDebtTokenAddress;
        address variableDebtTokenAddress;
        address interestRateStrategyAddress;
        uint128 accruedToTreasury;
        uint128 unbacked;
        uint128 isolationModeTotalDebt;
    }

    function getReserveData(address asset) external view returns (ReserveData memory);
    function getUserAccountData(address user) external view returns (
        uint256 totalCollateralBase,
        uint256 totalDebtBase,
        uint256 availableBorrowsBase,
        uint256 currentLiquidationThreshold,
        uint256 ltv,
        uint256 healthFactor
    );
    function getReservesList() external view returns (address[] memory);
}

// Aave V3 Oracle interface
interface IAaveOracle {
    function getAssetPrice(address asset) external view returns (uint256);
    function BASE_CURRENCY_UNIT() external view returns (uint256);
}

// Aave V3 Data Provider interface
interface IPoolDataProvider {
    function getReserveConfigurationData(address asset) external view returns (
        uint256 decimals,
        uint256 ltv,
        uint256 liquidationThreshold,
        uint256 liquidationBonus,
        uint256 reserveFactor,
        bool usageAsCollateralEnabled,
        bool borrowingEnabled,
        bool stableBorrowRateEnabled,
        bool isActive,
        bool isFrozen
    );

    function getReserveData(address asset) external view returns (
        uint256 unbacked,
        uint256 accruedToTreasuryScaled,
        uint256 totalAToken,
        uint256 totalStableDebt,
        uint256 totalVariableDebt,
        uint256 liquidityRate,
        uint256 variableBorrowRate,
        uint256 stableBorrowRate,
        uint256 averageStableBorrowRate,
        uint256 liquidityIndex,
        uint256 variableBorrowIndex,
        uint40 lastUpdateTimestamp
    );

    function getUserReserveData(address asset, address user) external view returns (
        uint256 currentATokenBalance,
        uint256 currentStableDebt,
        uint256 currentVariableDebt,
        uint256 principalStableDebt,
        uint256 scaledVariableDebt,
        uint256 stableBorrowRate,
        uint256 liquidityRate,
        uint40 stableRateLastUpdated,
        bool usageAsCollateralEnabled
    );
}

/**
 * @title AaveRiskAnalyzer
 * @notice Extract risk metrics from Aave for ABM simulation
 */
contract AaveRiskAnalyzer {
    // Aave V3 Mainnet addresses
    address public constant POOL = 0x87870Bca3F3fD6335C3F4ce8392D69350B4fA4E2;
    address public constant ORACLE = 0x54586bE62E3c3580375aE3723C145253060Ca0C2;
    address public constant DATA_PROVIDER = 0x7B4EB56E7CD4b454BA8ff71E4518426369a138a3;

    // Common assets
    address public constant WETH = 0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2;
    address public constant USDC = 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48;
    address public constant DAI = 0x6B175474E89094C44Da98b954EesC07bdfCd63;
    address public constant WBTC = 0x2260FAC5E5542a773Aa44fBCfeDf7C193bc2C599;

    struct ProtocolRiskMetrics {
        uint256 totalSupplyUSD;
        uint256 totalBorrowUSD;
        uint256 utilizationRate;      // basis points (10000 = 100%)
        uint256 avgLiquidationThreshold;
        uint256 riskiestHealthFactor; // from sampled users
        uint256 timestamp;
    }

    struct AssetRiskMetrics {
        address asset;
        uint256 totalSupply;
        uint256 totalBorrow;
        uint256 utilizationRate;
        uint256 liquidationThreshold;
        uint256 liquidationBonus;
        uint256 priceUSD;
        uint256 borrowRate;
        uint256 supplyRate;
    }

    struct UserRiskProfile {
        address user;
        uint256 totalCollateralUSD;
        uint256 totalDebtUSD;
        uint256 healthFactor;
        uint256 liquidationThreshold;
        bool isLiquidatable;
    }

    /**
     * @notice Get overall protocol risk metrics
     */
    function getProtocolRiskMetrics() external view returns (ProtocolRiskMetrics memory metrics) {
        IPool pool = IPool(POOL);
        IAaveOracle oracle = IAaveOracle(ORACLE);
        IPoolDataProvider dataProvider = IPoolDataProvider(DATA_PROVIDER);

        address[] memory reserves = pool.getReservesList();

        uint256 totalSupply = 0;
        uint256 totalBorrow = 0;
        uint256 weightedLiqThreshold = 0;

        for (uint i = 0; i < reserves.length; i++) {
            address asset = reserves[i];

            // Get reserve data
            (
                ,, // unbacked
                ,  // accruedToTreasury
                uint256 totalAToken,
                uint256 totalStableDebt,
                uint256 totalVariableDebt,
                ,,,,,, // rates and indices
            ) = dataProvider.getReserveData(asset);

            // Get price
            uint256 price = oracle.getAssetPrice(asset);
            uint256 baseUnit = oracle.BASE_CURRENCY_UNIT();

            // Get liquidation threshold
            (
                uint256 decimals,
                ,
                uint256 liqThreshold,
                ,,,,,,
            ) = dataProvider.getReserveConfigurationData(asset);

            // Calculate USD values (simplified)
            uint256 supplyUSD = (totalAToken * price) / (10 ** decimals);
            uint256 borrowUSD = ((totalStableDebt + totalVariableDebt) * price) / (10 ** decimals);

            totalSupply += supplyUSD;
            totalBorrow += borrowUSD;
            weightedLiqThreshold += liqThreshold * supplyUSD;
        }

        metrics.totalSupplyUSD = totalSupply;
        metrics.totalBorrowUSD = totalBorrow;
        metrics.utilizationRate = totalSupply > 0 ? (totalBorrow * 10000) / totalSupply : 0;
        metrics.avgLiquidationThreshold = totalSupply > 0 ? weightedLiqThreshold / totalSupply : 0;
        metrics.timestamp = block.timestamp;
    }

    /**
     * @notice Get risk metrics for a specific asset
     */
    function getAssetRiskMetrics(address asset) external view returns (AssetRiskMetrics memory metrics) {
        IAaveOracle oracle = IAaveOracle(ORACLE);
        IPoolDataProvider dataProvider = IPoolDataProvider(DATA_PROVIDER);

        (
            ,,
            uint256 totalAToken,
            uint256 totalStableDebt,
            uint256 totalVariableDebt,
            uint256 liquidityRate,
            uint256 variableBorrowRate,
            ,,,, // other data
        ) = dataProvider.getReserveData(asset);

        (
            uint256 decimals,
            ,
            uint256 liqThreshold,
            uint256 liqBonus,
            ,,,,, // other config
        ) = dataProvider.getReserveConfigurationData(asset);

        uint256 totalBorrow = totalStableDebt + totalVariableDebt;

        metrics.asset = asset;
        metrics.totalSupply = totalAToken;
        metrics.totalBorrow = totalBorrow;
        metrics.utilizationRate = totalAToken > 0 ? (totalBorrow * 10000) / totalAToken : 0;
        metrics.liquidationThreshold = liqThreshold;
        metrics.liquidationBonus = liqBonus;
        metrics.priceUSD = oracle.getAssetPrice(asset);
        metrics.borrowRate = variableBorrowRate;
        metrics.supplyRate = liquidityRate;
    }

    /**
     * @notice Get risk profile for a specific user
     */
    function getUserRiskProfile(address user) external view returns (UserRiskProfile memory profile) {
        IPool pool = IPool(POOL);

        (
            uint256 totalCollateralBase,
            uint256 totalDebtBase,
            ,
            uint256 currentLiquidationThreshold,
            ,
            uint256 healthFactor
        ) = pool.getUserAccountData(user);

        profile.user = user;
        profile.totalCollateralUSD = totalCollateralBase;
        profile.totalDebtUSD = totalDebtBase;
        profile.healthFactor = healthFactor;
        profile.liquidationThreshold = currentLiquidationThreshold;
        profile.isLiquidatable = healthFactor < 1e18; // Health factor < 1
    }

    /**
     * @notice Batch get user risk profiles
     * @param users Array of user addresses to analyze
     */
    function batchGetUserRiskProfiles(address[] calldata users)
        external
        view
        returns (UserRiskProfile[] memory profiles)
    {
        profiles = new UserRiskProfile[](users.length);
        IPool pool = IPool(POOL);

        for (uint i = 0; i < users.length; i++) {
            (
                uint256 totalCollateralBase,
                uint256 totalDebtBase,
                ,
                uint256 currentLiquidationThreshold,
                ,
                uint256 healthFactor
            ) = pool.getUserAccountData(users[i]);

            profiles[i] = UserRiskProfile({
                user: users[i],
                totalCollateralUSD: totalCollateralBase,
                totalDebtUSD: totalDebtBase,
                healthFactor: healthFactor,
                liquidationThreshold: currentLiquidationThreshold,
                isLiquidatable: healthFactor < 1e18
            });
        }
    }

    /**
     * @notice Calculate liquidation cascade risk
     * @param priceDropBps Price drop in basis points (1000 = 10%)
     * @param users Array of users to analyze
     * @return liquidatableCount Number of users that would be liquidatable
     * @return totalLiquidatableDebt Total debt that would be liquidatable
     */
    function calculateCascadeRisk(
        uint256 priceDropBps,
        address[] calldata users
    ) external view returns (
        uint256 liquidatableCount,
        uint256 totalLiquidatableDebt
    ) {
        IPool pool = IPool(POOL);

        for (uint i = 0; i < users.length; i++) {
            (
                uint256 totalCollateralBase,
                uint256 totalDebtBase,
                ,
                uint256 currentLiquidationThreshold,
                ,
                uint256 healthFactor
            ) = pool.getUserAccountData(users[i]);

            if (totalDebtBase == 0) continue;

            // Simulate price drop effect on health factor
            // New collateral value = old * (10000 - priceDropBps) / 10000
            uint256 newCollateral = (totalCollateralBase * (10000 - priceDropBps)) / 10000;
            uint256 newHealthFactor = (newCollateral * currentLiquidationThreshold) / totalDebtBase;

            // Check if would be liquidatable (HF < 10000 in basis points)
            if (newHealthFactor < 10000) {
                liquidatableCount++;
                totalLiquidatableDebt += totalDebtBase;
            }
        }
    }
}
