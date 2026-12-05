import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd
import os

# Data for Proposer Entropy (actor/entropy_loss)
proposer_data = {
    "Iteration": [1, 2, 3, 4, 5] * 2,
    "Entropy": [0.630, 0.576, 0.553, 0.566, 0.552,  # diffprog
                0.953, 0.815, 0.824, 0.933, 0.823], # vdrop075
    "Method": ["Baseline"] * 5 + ["DiffProg + VDrop"] * 5
}

# Data for Solver Entropy (actor/entropy_loss)
solver_data = {
    "Iteration": [1, 2, 3, 4, 5] * 2,
    "Entropy": [0.183, 0.350, 0.199, 0.231, 0.264,  # diffprog
                1.121, 0.915, 1.031, 0.818, 1.133], # vdrop075
    "Method": ["Baseline"] * 5 + ["DiffProg + VDrop"] * 5
}

df_proposer = pd.DataFrame(proposer_data)
df_solver = pd.DataFrame(solver_data)

# Setup plotting style
sns.set_theme(style="whitegrid")
plt.rcParams.update({'font.size': 12})

fig, axes = plt.subplots(1, 2, figsize=(14, 5))

# Plot Proposer Entropy
sns.lineplot(ax=axes[0], data=df_proposer, x="Iteration", y="Entropy", hue="Method", 
             marker="o", linewidth=2.5, palette=["#c0392b", "#d35400"])
axes[0].set_title("Proposer Entropy", fontweight='bold')
axes[0].set_ylabel("Entropy Loss")
axes[0].set_ylim(0.4, 1.2)
axes[0].set_xticks([1, 2, 3, 4, 5])

# Plot Solver Entropy
sns.lineplot(ax=axes[1], data=df_solver, x="Iteration", y="Entropy", hue="Method", 
             marker="s", linewidth=2.5, palette=["#c0392b", "#d35400"])
axes[1].set_title("Solver Entropy", fontweight='bold')
axes[1].set_ylabel("Entropy Loss")
axes[1].set_ylim(0.0, 1.4)
axes[1].set_xticks([1, 2, 3, 4, 5])

plt.tight_layout()

# Save the plot
output_path = os.path.join(os.getenv("STORAGE_PATH", "./rzero_artifacts"), "analysis/entropy_comparison.png")
os.makedirs(os.path.dirname(output_path), exist_ok=True)
plt.savefig(output_path, dpi=300)
print(f"Plot saved to: {output_path}")
