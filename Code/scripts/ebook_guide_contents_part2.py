"""Original study guide manuscripts, vector SVG diagrams, tables, exercises, and references (Guides 5-8)."""

# Guide 5: EB96B927F0519E — Foundations of Statistical Learning: A Practical Study Guide
# Guide 6: EB822F39B6E9F8 — Algorithms and Problem Solving: An Original Study Guide
# Guide 7: EBECCB274E887B — Civic Rhetoric and Debate: An Original Learning Handbook
# Guide 8: EBA0660953854F — Typography and Editorial Design: An Original Study Workbook

GUIDE_5 = {
    "ebook_id": "EB96B927F0519E",
    "title": "Foundations of Statistical Learning: A Practical Study Guide",
    "subtitle": "Mathematical derivations, bias-variance decomposition, regression, classification, trees, cross-validation, regularization, and Python workflows.",
    "category": "Science",
    "genre": "Machine Learning, Statistics",
    "cover_motif": "Statistical Learning  ·  Estimation, Generalization & Regularization",
    "description": (
        "An original Smart Library practical study guide explaining supervised and unsupervised statistical "
        "learning, regression, classification, bias-variance trade-off, cross-validation, and Ridge/Lasso regularization."
    ),
    "learning_objectives": [
        "Formulate prediction problems cleanly using input feature spaces, target responses, and loss functions.",
        "Derive Ordinary Least Squares regression, Logistic log-odds probability, and L1/L2 penalized objectives.",
        "Interpret Bias-Variance Decomposition mathematically to diagnose underfitting versus overfitting.",
        "Validate models rigorously without data leakage using k-fold cross-validation and proper metrics.",
        "Implement reproducible statistical learning pipelines cleanly in Python using scikit-learn and NumPy.",
    ],
    "chapters": [
        {
            "heading": "Statistical Learning Fundamentals",
            "body_html": """
<p>Statistical learning develops mathematical and algorithmic frameworks for extracting reliable predictive or structural relationships from finite, noisy observations. Given an observed dataset <i>D = {(x<sub>1</sub>, y<sub>1</sub>), ..., (x<sub>n</sub>, y<sub>n</sub>)}</i> where each input vector <i>x<sub>i</sub></i> resides in <i>R<sup>p</sup></i>, we assume outcomes obey <i>Y = f(X) + ε</i>, where <i>f</i> denotes the unknown systematic relationship and <i>ε</i> captures zero-mean irreducible variation. The goal is to estimate <i>f̂(X)</i> not simply to memorize training records, but to minimize expected prediction error on unseen future samples drawn from the same data distribution.</p>
<p>Minimizing loss solely on training examples encourages flexible estimators to track accidental sampling noise—a failure mode called <b>overfitting</b>. Conversely, constraining <i>f̂</i> too rigidly misses curved or interactive signal structure—called <b>underfitting</b>. Balancing estimation flexibility against finite sample stability anchors every practical modelling decision.</p>
""",
        },
        {
            "heading": "Supervised and Unsupervised Learning",
            "body_html": """
<p>Statistical methods split into two foundational paradigms depending on whether target response labels <i>Y</i> accompany feature observations <i>X</i>:</p>
<table class="data-table">
  <thead>
    <tr><th>Paradigm</th><th>Data Available</th><th>Primary Tasks</th><th>Representative Techniques</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Supervised Learning</b></td><td>Paired features + target labels (x<sub>i</sub>, y<sub>i</sub>)</td><td>Continuous regression &amp; discrete classification</td><td>Linear/Logistic regression, Ridge/Lasso, Trees, Ensembles</td></tr>
    <tr><td><b>Unsupervised Learning</b></td><td>Unlabelled features x<sub>i</sub> only</td><td>Dimensionality reduction &amp; latent clustering</td><td>PCA, k-Means clustering, Hierarchical linkage</td></tr>
  </tbody>
</table>
<p>Notice that unsupervised representations often feed supervised pipelines downstream—for instance, summarizing high-dimensional borrowing matrices via low-rank projections before forecasting library book demand.</p>
""",
        },
        {
            "heading": "Linear Regression",
            "body_html": """
<p>Multiple linear regression models a quantitative outcome as a linear combination of input predictors: <i>ŷ = β<sub>0</sub> + β<sub>1</sub>x<sub>1</sub> + ... + β<sub>p</sub>x<sub>p</sub></i>. Using compact matrix notation <b>X ∈ R<sup>n×(p+1)</sup></b> (with a leading column of ones for intercept <i>β<sub>0</sub></i>), Ordinary Least Squares (OLS) selects coefficient vector <b>β̂</b> minimizing Residual Sum of Squares (RSS):</p>
<div class="formula-block">RSS(β) = ||y - Xβ||<sub>2</sub><sup>2</sup>   ⇒   Normal Equation Solution: β̂ = (X<sup>T</sup>X)<sup>-1</sup> X<sup>T</sup>y</div>
<p>Under classical Gauss-Markov assumptions (linearity, independent zero-mean homoscedastic errors, and full column rank of <i>X</i>), OLS produces the Best Linear Unbiased Estimator (BLUE). Whenever predictors correlate strongly (multicollinearity), however, matrix <i>X<sup>T</sup>X</i> becomes ill-conditioned, inflating coefficient variance drastically and motivating regularization.</p>
""",
        },
        {
            "heading": "Logistic Regression",
            "body_html": """
<p>When target outcome <i>Y ∈ {0, 1}</i> represents a binary event—such as whether an overdue notice results in book return within seven days—linear predictions can wander outside <code>[0, 1]</code>. Logistic regression preserves linear interpretability on the log-odds scale by wrapping <i>z = β<sub>0</sub> + β<sup>T</sup>x</i> inside the smooth sigmoid transformation:</p>
<div class="formula-block">P(Y = 1 | x) = σ(z) = 1 / (1 + e<sup>-z</sup>)   ⇔   log( p / (1 - p) ) = β<sub>0</sub> + β<sup>T</sup>x</div>
<p>Coefficients <b>β̂</b> are estimated via Maximum Likelihood (minimizing binary cross-entropy loss) through numerical optimization such as L-BFGS or Newton-Raphson, because no closed-form algebraic inverse exists like in OLS.</p>
""",
        },
        {
            "heading": "Classification Methods",
            "body_html": """
<p>Beyond logistic decision boundaries, statistical classifiers adopt distinct geometric strategies. <b>Linear Discriminant Analysis (LDA)</b> models class-conditional feature distributions as multivariate Gaussians sharing covariance matrices, generating stable linear Bayes boundaries. <b>k-Nearest Neighbours (k-NN)</b> makes zero global parametric assumptions, predicting via majority vote among the <i>k</i> closest feature points—effective when decision surfaces bend irregularly, provided features are standardized onto comparable numeric scales beforehand.</p>
""",
        },
        {
            "heading": "Decision Trees",
            "body_html": """
<p>Decision trees partition predictor space recursively using axis-aligned binary splits (e.g., <code>overdue_days ≤ 7</code>). At each node, the algorithm chooses the feature and threshold maximizing child node purity, measured for classification via <b>Gini Impurity</b> or <b>Shannon Entropy</b>, and for regression via Variance Reduction:</p>
<div class="formula-block">Gini(t) = 1 - ∑<sub>k</sub> p(k | t)<sup>2</sup>   |   Entropy(t) = - ∑<sub>k</sub> p(k | t) log<sub>2</sub> p(k | t)</div>
<p>Single deep trees exhibit low bias yet high variance: perturbing a handful of training rows can flip top splits completely. Ensemble families solve this instability directly: <b>Random Forests</b> train decorrelated trees across bootstrap resamples and random feature subsets to crush variance, while <b>Gradient Boosted Trees</b> grow shallow trees sequentially to correct prior residual errors.</p>
""",
        },
        {
            "heading": "Model Evaluation Metrics",
            "body_html": """
<p>Evaluating a model using raw classification accuracy fails severely on imbalanced outcomes. If 96% of library loans return on time, a trivial constant rule predicting "On Time" scores 96% accuracy while catching zero late risks. Practitioners therefore inspect confusion-matrix ratios—<b>Precision</b> (TP / (TP + FP)), <b>Recall</b> (TP / (TP + FN)), harmonic <b>F1-Score</b>, threshold-independent <b>ROC-AUC</b>, and regression error norms (<b>MAE</b>, <b>RMSE</b>, and <b>R<sup>2</sup></b>).</p>
""",
        },
        {
            "heading": "Bias-Variance Tradeoff",
            "body_html": """
<p>At any test point <i>x<sub>0</sub></i>, expected squared prediction error of an estimator <i>f̂</i> over repeated training samples decomposes cleanly into three additive nonnegative terms:</p>
<div class="formula-block">E[ (y<sub>0</sub> - f̂(x<sub>0</sub>))<sup>2</sup> ] = Var(f̂(x<sub>0</sub>)) + [ Bias(f̂(x<sub>0</sub>)) ]<sup>2</sup> + Var(ε)</div>
<div class="diagram-wrap">
<svg width="450" height="145" viewBox="0 0 450 145" xmlns="http://www.w3.org/2000/svg">
  <rect x="46" y="14" width="386" height="98" fill="#FAF8F3" stroke="#D6CFC0" stroke-width="1"/>
  <path d="M 54 32 Q 160 88, 250 96 T 420 99" fill="none" stroke="#B28236" stroke-width="2" stroke-dasharray="4,3"/>
  <path d="M 54 100 Q 220 94, 320 68 T 420 26" fill="none" stroke="#7D2E38" stroke-width="2" stroke-dasharray="2,2"/>
  <path d="M 54 24 Q 175 88, 240 62 T 420 20" fill="none" stroke="#1E4D3B" stroke-width="2.5"/>
  <line x1="234" y1="14" x2="234" y2="112" stroke="#1E4D3B" stroke-width="1" stroke-dasharray="3,2"/>
  <circle cx="234" cy="61" r="3.5" fill="#1E4D3B"/>
  <text x="234" y="25" text-anchor="middle" font-size="8.2" font-weight="bold" fill="#1E4D3B">Optimal Complexity</text>
  <text x="95" y="45" font-size="8.3" fill="#7D5A1E">Squared Bias</text>
  <text x="342" y="42" font-size="8.3" fill="#7D2E38">Variance</text>
  <text x="155" y="76" font-size="8.5" font-weight="bold" fill="#1E4D3B">Total Test MSE</text>
  <text x="239" y="128" text-anchor="middle" font-size="8.5" fill="#252923">Model Flexibility / Degrees of Freedom →</text>
</svg>
<div class="diagram-caption">Figure 5.1: Classic U-shaped test MSE curve arising from opposing monotonic trajectories of squared bias and estimation variance.</div>
</div>
<p>Simple models exhibit low variance across training subsets yet high approximation <b>bias</b>. Overly expressive models eliminate training bias while magnifying <b>variance</b> whenever inputs fluctuate slightly. Optimal generalization rests cleanly at the bottom of the U-curve where incremental variance offsets bias reduction.</p>
""",
        },
        {
            "heading": "Cross-Validation",
            "body_html": """
<p>Because test outcomes are unavailable during model tuning, <b>k-Fold Cross-Validation</b> partitions training rows randomly into <i>k</i> roughly equal folds (typically <i>k = 5</i> or <i>10</i>). Each fold acts sequentially once as validation while the remaining <i>k - 1</i> folds fit parameters, averaging validation error across all <i>k</i> splits. Crucially, feature scaling (<code>StandardScaler</code>), imputation, and feature selection must fit <b>strictly inside each training fold</b> using pipeline objects; scaling across the entire dataset beforehand leaks validation variance into training and biases performance estimates optimistically.</p>
""",
        },
        {
            "heading": "Regularization: Ridge (L2) vs. Lasso (L1)",
            "body_html": """
<p>Regularization curbs coefficient variance cleanly by adding a complexity penalty weighted by hyperparameter <i>λ ≥ 0</i> onto Residual Sum of Squares:</p>
<table class="data-table">
  <thead>
    <tr><th>Penalty Family</th><th>Minimized Objective</th><th>Geometric &amp; Modelling Effect</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Ridge (L2)</b></td><td>RSS + λ ∑<sub>j=1..p</sub> β<sub>j</sub><sup>2</sup></td><td>Smoothly shrinks correlated coefficients proportionally toward zero; retains all predictors.</td></tr>
    <tr><td><b>Lasso (L1)</b></td><td>RSS + λ ∑<sub>j=1..p</sub> |β<sub>j</sub>|</td><td>Diamond constraint corners force weak coefficients strictly to zero (automatic sparsity).</td></tr>
    <tr><td><b>Elastic Net</b></td><td>RSS + λ [ α ∑ |β<sub>j</sub>| + (1-α)/2 ∑ β<sub>j</sub><sup>2</sup> ]</td><td>Blends L1 sparsity with L2 grouped shrinkage over strongly correlated predictors.</td></tr>
  </tbody>
</table>
<div class="diagram-wrap">
<svg width="450" height="118" viewBox="0 0 450 118" xmlns="http://www.w3.org/2000/svg">
  <rect x="16" y="10" width="195" height="98" rx="4" fill="#FAF8F3" stroke="#D6CFC0"/>
  <line x1="30" y1="62" x2="195" y2="62" stroke="#9EA49B" stroke-width="0.9"/>
  <line x1="112" y1="18" x2="112" y2="100" stroke="#9EA49B" stroke-width="0.9"/>
  <polygon points="112,32 142,62 112,92 82,62" fill="#E8DFCE" stroke="#B28236" stroke-width="1.6"/>
  <ellipse cx="152" cy="36" rx="28" ry="16" fill="none" stroke="#1E4D3B" stroke-width="1.3"/>
  <circle cx="142" cy="62" r="3" fill="#7D2E38"/>
  <text x="112" y="24" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#7D5A1E">Lasso L1 Diamond (Sparse)</text>
  <rect x="238" y="10" width="195" height="98" rx="4" fill="#FAF8F3" stroke="#D6CFC0"/>
  <line x1="252" y1="62" x2="417" y2="62" stroke="#9EA49B" stroke-width="0.9"/>
  <line x1="335" y1="18" x2="335" y2="100" stroke="#9EA49B" stroke-width="0.9"/>
  <circle cx="335" cy="62" r="28" fill="#E6EFEA" stroke="#1E4D3B" stroke-width="1.6"/>
  <ellipse cx="375" cy="36" rx="28" ry="16" fill="none" stroke="#B28236" stroke-width="1.3"/>
  <circle cx="355" cy="42" r="3" fill="#7D2E38"/>
  <text x="335" y="24" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#1E4D3B">Ridge L2 Disk (Smooth)</text>
</svg>
<div class="diagram-caption">Figure 5.2: Contrasting L1 diamond corners (inducing exact zero parameters) against smooth spherical L2 Ridge shrinkage.</div>
</div>
<p>Always standardize predictors to zero mean and unit variance before fitting Ridge or Lasso so penalty strength <i>λ</i> applies symmetrically regardless of unit scale (e.g., rupees vs. years).</p>
""",
        },
        {
            "heading": "Feature Selection",
            "body_html": """
<p>Pruning irrelevant or redundant features accelerates convergence, sharpens model interpretability, and reduces variance in high-dimensional tables. Approaches fall into three strategies: <b>Filter Methods</b> (variance thresholds, Pearson/mutual-information screening), <b>Wrapper Methods</b> (Forward Stepwise Selection and Recursive Feature Elimination guided by cross-validated scores), and <b>Embedded Methods</b> (Lasso sparsity or tree impurity importance measured inside fitting itself).</p>
<div class="note-box"><span class="box-label">Preventing Selection Bias Under Cross-Validation</span>
Screening top correlated features across the full sample <i>before</i> splitting into k-Fold CV artificially inflates validation R<sup>2</sup> because target labels already influenced feature filtering. Always embed feature selection inside each cross-validation training fold!</div>
""",
        },
        {
            "heading": "Python Examples Using Open-Source Libraries",
            "body_html": """
<pre class="code-block">import numpy as np
from sklearn.model_selection import KFold, cross_val_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge, Lasso

rng = np.random.default_rng(42)
X = rng.normal(size=(120, 8))
y = 2.5 * X[:, 0] - 1.4 * X[:, 2] + rng.normal(scale=0.6, size=120)

cv = KFold(n_splits=5, shuffle=True, random_state=42)
ridge_pipe = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
lasso_pipe = make_pipeline(StandardScaler(), Lasso(alpha=0.1))

print("Ridge CV R2:", round(cross_val_score(ridge_pipe, X, y, cv=cv).mean(), 4))
print("Lasso CV R2:", round(cross_val_score(lasso_pipe, X, y, cv=cv).mean(), 4))</pre>
<p>Using <code>make_pipeline(StandardScaler(), Ridge(...))</code> guarantees zero fold-to-fold scaling leakage automatically during <code>cross_val_score</code>.</p>
""",
        },
        {
            "heading": "Practice Problems and Worked Solutions",
            "body_html": """
<div class="exercise-box"><span class="box-label">Problem 5.1 — Log-Odds Computation</span>
A fitted logistic classifier yields <code>z = -1.2 + 0.8x<sub>1</sub></code>. Compute predicted probability at <code>x<sub>1</sub> = 2.5</code>. <b>Solution:</b> <code>z = -1.2 + 2.0 = +0.8</code>; thus <code>P(Y=1) = 1 / (1 + e<sup>-0.8</sup>) ≈ 1 / (1 + 0.4493) ≈ 0.690</code> (69.0%).</div>
<div class="exercise-box"><span class="box-label">Problem 5.2 — Diagnosing Bias vs. Variance</span>
A tree regressor scores Training RMSE = 0.04 and 5-Fold Validation RMSE = 1.85. Diagnose whether bias or variance dominates and propose two remedies. <b>Solution:</b> High validation error alongside near-zero training error indicates high <b>variance (overfitting)</b>; constrain tree <code>max_depth</code>/<code>min_samples_leaf</code> or average into a Random Forest ensemble.</div>
<div class="exercise-box"><span class="box-label">Problem 5.3 — Ridge Closed-Form Solution vs. OLS Invertibility</span>
Why can Ridge regression solve datasets where <i>p &gt; n</i> (more predictors than observations) cleanly when Ordinary Least Squares breaks down? <b>Solution:</b> In OLS, <code>X<sup>T</sup>X</code> becomes singular (non-invertible) whenever <code>rank(X) ≤ n &lt; p</code>. Adding positive diagonal ridge mass <code>λI</code> produces <code>(X<sup>T</sup>X + λI)<sup>-1</sup> X<sup>T</sup>y</code>, guaranteeing strictly positive eigenvalues and unique solvability for every <code>λ &gt; 0</code>.</div>
""",
        },
    ],
    "references": [
        {
            "source": "scikit-learn Official User Guide — Supervised Learning, Cross-Validation & Pipelines",
            "note": "Authoritative Python open-source documentation for linear models, trees, and leak-free CV pipelines.",
            "url": "https://scikit-learn.org/stable/user_guide.html",
        },
        {
            "source": "James, G., Witten, D., Hastie, T., & Tibshirani, R. — An Introduction to Statistical Learning (ISLR Python)",
            "note": "Free open-access academic textbook published officially by the authors with Python labs.",
            "url": "https://www.statlearning.com/",
        },
        {
            "source": "Stanford CS229 — Machine Learning Open Lecture Notes",
            "note": "University course notes covering bias-variance, GLM regression, and regularization proofs.",
            "url": "https://cs229.stanford.edu/",
        },
        {
            "source": "NumPy Official Reference Manual",
            "note": "Vectorized linear algebra and reproducible RNG API documentation.",
            "url": "https://numpy.org/doc/stable/",
        },
    ],
}


GUIDE_6 = {
    "ebook_id": "EB822F39B6E9F8",
    "title": "Algorithms and Problem Solving: An Original Study Guide",
    "subtitle": "Rigorous complexity analysis, Big-O bounds, sorting, recursion, divide-and-conquer, greedy optimization, dynamic programming, graphs, and Python tracing.",
    "category": "Academic",
    "genre": "Algorithms, Graph Theory",
    "cover_motif": "Algorithmic Design  ·  Complexity, DP, Graphs & Python",
    "description": (
        "An original Smart Library academic study guide covering asymptotic analysis, searching and sorting, "
        "recursion, divide and conquer, greedy methods, dynamic programming, graphs, and Python worked implementations."
    ),
    "learning_objectives": [
        "Express worst-case, average-case, and space growth cleanly using Big-O, Theta, and Omega notation.",
        "Analyze recurrence relations via recursion trees and the Master Theorem.",
        "Contrast linear, logarithmic binary, merge, quicksort, and heap operations step by step.",
        "Formulate greedy choice invariants and dynamic-programming subproblem tables rigorously.",
        "Select appropriate graph traversals (BFS, DFS, Dijkstra) and linear/hash/tree data structures.",
    ],
    "chapters": [
        {
            "heading": "Algorithm Fundamentals",
            "body_html": """
<p>An <b>algorithm</b> is an unambiguous finite procedure transforming well-specified inputs into verified outputs regardless of hardware vendor or programming syntax. Evaluating correctness relies on proving <b>loop invariants</b>—conditions verified true before iteration zero, preserved across each inductive step, and yielding correctness at termination—alongside halting proofs showing state metrics shrink monotonically toward termination.</p>
<p>Rather than timing milliseconds on one specific CPU—which blurs hardware caching, OS scheduling, and interpreter overhead—computer scientists abstract resource cost as exact functions of input size <i>n</i>.</p>
""",
        },
        {
            "heading": "Time and Space Complexity",
            "body_html": """
<p><b>Time complexity</b> counts primitive constant-time operations (comparisons, array indexing, arithmetic updates) as a function <i>T(n)</i>, whereas <b>space complexity</b> bounds auxiliary heap structures and recursion stack frames beyond input storage. For example, in-place Iterative Binary Search consumes <code>O(1)</code> auxiliary space, while top-down Merge Sort allocates <code>O(n)</code> temporary scratch arrays plus <code>O(log n)</code> recursion stack depth.</p>
""",
        },
        {
            "heading": "Big-O, Theta, and Omega Notation",
            "body_html": """
<p>Asymptotic notations classify scaling behavior as input size <i>n</i> grows large while ignoring machine-specific constant multipliers and lower-order terms:</p>
<ul>
  <li><b>Big-O — O(g(n)):</b> Asymptotic <i>upper bound</i>; <i>f(n) ≤ c · g(n)</i> for all <i>n ≥ n<sub>0</sub></i>.</li>
  <li><b>Big-Omega — Ω(g(n)):</b> Asymptotic <i>lower bound</i>; algorithm requires at least proportional steps.</li>
  <li><b>Big-Theta — Θ(g(n)):</b> Asymptotic <i>tight bound</i> holding above and below simultaneously.</li>
</ul>
<div class="diagram-wrap">
<svg width="450" height="135" viewBox="0 0 450 135" xmlns="http://www.w3.org/2000/svg">
  <rect x="48" y="12" width="380" height="94" fill="#FAF8F3" stroke="#D6CFC0" stroke-width="1"/>
  <path d="M 54 100 L 145 16" fill="none" stroke="#7D2E38" stroke-width="2"/>
  <path d="M 54 100 Q 220 75, 395 20" fill="none" stroke="#B28236" stroke-width="2"/>
  <line x1="54" y1="100" x2="415" y2="52" stroke="#1E4D3B" stroke-width="2"/>
  <path d="M 54 100 Q 170 88, 415 84" fill="none" stroke="#24221F" stroke-width="1.8" stroke-dasharray="4,2"/>
  <text x="155" y="25" font-size="8.4" font-weight="bold" fill="#7D2E38">O(n^2)</text>
  <text x="372" y="34" font-size="8.4" font-weight="bold" fill="#7D5A1E">O(n log n)</text>
  <text x="380" y="65" font-size="8.4" font-weight="bold" fill="#1E4D3B">O(n)</text>
  <text x="375" y="96" font-size="8.4" fill="#24221F">O(log n)</text>
  <text x="238" y="122" text-anchor="middle" font-size="8.5" fill="#252923">Input Size n →  (Relative Operation Growth)</text>
</svg>
<div class="diagram-caption">Figure 6.1: Separation between quadratic, linearithmic, linear, and logarithmic growth classes at moderate scale.</div>
</div>
""",
        },
        {
            "heading": "Searching Algorithms",
            "body_html": """
<p>Unordered lists demand linear scanning in <code>O(n)</code> worst-case inspections. Once items sit in sorted order (or indexed B-Trees), <b>Binary Search</b> halves the candidate interval at every comparison step, finishing in <code>O(log n)</code>. At <i>n = 1,048,576</i> catalog records, Binary Search requires at most <code>20</code> comparisons—versus one million in linear scan.</p>
<div class="example-box"><span class="box-label">Step-by-Step Trace: Binary Search for target = 37 in [8, 14, 21, 29, 37, 44, 58]</span>
<b>Step 1:</b> <code>lo=0, hi=6, mid=3</code> (value <code>29 &lt; 37</code>) → advance <code>lo = 4</code>.<br/>
<b>Step 2:</b> <code>lo=4, hi=6, mid=5</code> (value <code>44 &gt; 37</code>) → shrink <code>hi = 4</code>.<br/>
<b>Step 3:</b> <code>lo=4, hi=4, mid=4</code> (value <code>37 == 37</code>) → <b>found at index 4</b>.</div>
""",
        },
        {
            "heading": "Sorting Algorithms",
            "body_html": """
<p>Comparison-based sorting cannot beat <code>Ω(n log n)</code> worst-case comparisons because <i>n!</i> distinct permutations demand binary decision tree height <code>log<sub>2</sub>(n!) = Θ(n log n)</code>. Hybrid production algorithms such as Python's <b>Timsort</b> exploit pre-sorted runs occurring naturally in real datasets while still guaranteeing <code>O(n log n)</code> worst-case latency and full stability (preserving relative order among equal keys).</p>
<table class="data-table">
  <thead>
    <tr><th>Algorithm</th><th>Worst-Case Time</th><th>Average Time</th><th>Extra Space</th><th>Stable?</th></tr>
  </thead>
  <tbody>
    <tr><td>Insertion Sort</td><td>O(n<sup>2</sup>)</td><td>O(n<sup>2</sup>)</td><td>O(1)</td><td>Yes</td></tr>
    <tr><td>Merge Sort</td><td>O(n log n)</td><td>O(n log n)</td><td>O(n)</td><td>Yes</td></tr>
    <tr><td>Quicksort (Randomized)</td><td>O(n<sup>2</sup>) rare</td><td>O(n log n)</td><td>O(log n)</td><td>No</td></tr>
    <tr><td>Timsort (Python sorted)</td><td>O(n log n)</td><td>O(n log n)</td><td>O(n)</td><td>Yes</td></tr>
  </tbody>
</table>
<div class="example-box"><span class="box-label">Stability Example in Multi-Key Sorting</span>
Suppose we sort library records first by <code>title</code> ascending, then by <code>category</code> ascending. A <b>stable</b> sort preserves alphabetical title order within each matching category without needing complex tuple comparisons in reversed priority passes.</div>
""",
        },
        {
            "heading": "Recursion",
            "body_html": """
<p>Recursion defines problems cleanly in terms of smaller self-similar instances down to explicit <b>base cases</b>. Every valid recursive routine guarantees two invariants: (1) direct termination at minimal inputs without further self-calls, and (2) strict reduction of structural size on every call so stack frames never overflow infinitely. Guarding against Python's default recursion depth (~1,000 frames) leads practitioners to convert deep linear chains cleanly into iteration when scale exceeds bounded logarithmic depth.</p>
""",
        },
        {
            "heading": "Divide and Conquer",
            "body_html": """
<p><b>Divide and Conquer</b> splits an input into <i>a</i> disjoint subproblems of size <i>n / b</i>, solves them recursively, and merges partial outputs in time <i>f(n)</i>, yielding recurrence <code>T(n) = aT(n/b) + f(n)</code>. Applying the <b>Master Theorem</b> to Merge Sort (<code>a=2, b=2, f(n)=Θ(n)</code>) places work equally across all <code>log<sub>2</sub> n</code> recursion tree levels, summing cleanly to <code>Θ(n log n)</code>.</p>
""",
        },
        {
            "heading": "Greedy Algorithms",
            "body_html": """
<p>Greedy algorithms build global solutions iteratively by selecting the locally optimal choice at each decision step without backtracking. Unlike general heuristics, true greedy optimality requires proving two strict structural properties: the <b>Greedy Choice Property</b> (a locally best decision belongs inside at least one globally optimal solution) and <b>Optimal Substructure</b>. Classic valid examples include Activity Selection (sorting intervals by earliest finish time) and Huffman prefix-free encoding.</p>
""",
        },
        {
            "heading": "Dynamic Programming",
            "body_html": """
<p>When naive recursion recomputes identical subproblems exponentially many times (such as naive Fibonacci or sequence alignment), <b>Dynamic Programming (DP)</b> stores subproblem answers once—either top-down via <i>memoization</i> or bottom-up via iterative <i>tabulation</i>. Solving the <b>0/1 Knapsack</b> capacity problem over <i>n</i> items and integer capacity <i>W</i> fills a <code>(n+1)×(W+1)</code> table in pseudo-polynomial time <code>O(nW)</code> instead of <code>O(2<sup>n</sup>)</code> subsets.</p>
<div class="formula-block">dp[i][w] = max( dp[i-1][w],  value[i] + dp[i-1][w - weight[i]] )  if weight[i] ≤ w</div>
<pre class="code-block">def knapsack_01_bottom_up(weights: list[int], values: list[int], capacity: int) -> int:
    \"\"\"Space-optimized 1D Dynamic Programming table in O(n * capacity) time.\"\"\"
    dp = [0] * (capacity + 1)
    for w_i, v_i in zip(weights, values):
        for cap in range(capacity, w_i - 1, -1):  # Reverse sweep preserves 0/1 uniqueness
            dp[cap] = max(dp[cap], v_i + dp[cap - w_i])
    return dp[capacity]</pre>
<p>Iterating capacity downward prevents reusing item <i>i</i> multiple times within the same state sweep—a classic 1D DP invariant distinguishing 0/1 Knapsack from Unbounded Knapsack.</p>
""",
        },
        {
            "heading": "Graph Algorithms",
            "body_html": """
<p>Graphs <i>G = (V, E)</i> model networked relationships cleanly—from prerequisite course DAGs to physical road distances. <b>Breadth-First Search (BFS)</b> visits vertices layer by layer via a FIFO queue, finding unweighted minimum hop paths in <code>O(|V| + |E|)</code>. <b>Depth-First Search (DFS)</b> explores branches deeply using recursion/stacks to detect cycles or produce topological orderings. When edges carry nonnegative weights, <b>Dijkstra's Algorithm</b> maintains shortest finalized distances greedily with a binary min-heap in <code>O((|V| + |E|) log |V|)</code>.</p>
<div class="diagram-wrap">
<svg width="450" height="105" viewBox="0 0 450 105" xmlns="http://www.w3.org/2000/svg">
  <rect x="12" y="8" width="426" height="88" rx="4" fill="#FAF8F3" stroke="#D6CFC0"/>
  <circle cx="70" cy="52" r="16" fill="#1E4D3B"/>
  <text x="70" y="56" text-anchor="middle" font-size="10" font-weight="bold" fill="#FFFFFF">A (0)</text>
  <circle cx="190" cy="28" r="16" fill="#FAF6EC" stroke="#B28236" stroke-width="1.5"/>
  <text x="190" y="32" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#1E4D3B">C (2)</text>
  <circle cx="240" cy="76" r="16" fill="#FAF6EC" stroke="#B28236" stroke-width="1.5"/>
  <text x="240" y="80" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#1E4D3B">B (3)</text>
  <circle cx="375" cy="52" r="16" fill="#24221F"/>
  <text x="375" y="56" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#FFFFFF">D (5)</text>
  <line x1="86" y1="48" x2="174" y2="30" stroke="#1E4D3B" stroke-width="1.8"/>
  <text x="126" y="31" font-size="8.5" font-weight="bold" fill="#1E4D3B">w=2</text>
  <line x1="86" y1="56" x2="224" y2="74" stroke="#9EA49B" stroke-width="1.2" stroke-dasharray="3,2"/>
  <text x="145" y="76" font-size="8.2" fill="#555C53">w=4</text>
  <line x1="204" y1="36" x2="228" y2="63" stroke="#1E4D3B" stroke-width="1.8"/>
  <text x="225" y="47" font-size="8.5" font-weight="bold" fill="#1E4D3B">w=1</text>
  <line x1="256" y1="74" x2="359" y2="55" stroke="#1E4D3B" stroke-width="1.8"/>
  <text x="310" y="76" font-size="8.5" font-weight="bold" fill="#1E4D3B">w=2</text>
  <line x1="206" y1="28" x2="359" y2="48" stroke="#9EA49B" stroke-width="1.2" stroke-dasharray="3,2"/>
  <text x="292" y="29" font-size="8.2" fill="#555C53">w=5</text>
</svg>
<div class="diagram-caption">Figure 6.2: Weighted graph illustrating edge relaxation along A → C → B → D yielding minimum total cost 5.</div>
</div>
""",
        },
        {
            "heading": "Core Data Structures",
            "body_html": """
<p>Algorithm efficiency pairs tightly with memory organization: <b>Dynamic Arrays</b> give <code>O(1)</code> random indexing; <b>Hash Tables</b> deliver <code>O(1)</code> expected membership checks; <b>Min/Max Heaps</b> support priority extraction in <code>O(log n)</code>; and <b>Balanced Binary Search Trees / B-Trees</b> maintain ordered range traversals reliably under inserts and deletes.</p>
<table class="data-table">
  <thead>
    <tr><th>Data Structure</th><th>Lookup by Key/Index</th><th>Insert (Amortized)</th><th>Ordered Range Query</th></tr>
  </thead>
  <tbody>
    <tr><td>Python <code>list</code> (Dynamic Array)</td><td>O(1) by index</td><td>O(1) append / O(n) front</td><td>O(n) unless maintained sorted</td></tr>
    <tr><td>Python <code>dict</code> / <code>set</code> (Hash Table)</td><td>O(1) expected</td><td>O(1) expected</td><td>O(n log n) requires sorting</td></tr>
    <tr><td>Binary Min-Heap (<code>heapq</code>)</td><td>O(1) minimum only</td><td>O(log n) push/pop</td><td>O(n log n) full extraction</td></tr>
    <tr><td>Balanced B-Tree (SQLite Index)</td><td>O(log n) worst-case</td><td>O(log n) worst-case</td><td>O(log n + k) ordered cursor scan</td></tr>
  </tbody>
</table>
""",
        },
        {
            "heading": "Worked Problems and Python Implementations",
            "body_html": """
<pre class="code-block">import heapq

def dijkstra_shortest_paths(graph: dict[str, list[tuple[str, int]]], start: str) -> dict[str, int]:
    \"\"\"Compute shortest nonnegative path costs from start node in O((V + E) log V).\"\"\"
    dist = {start: 0}
    pq = [(0, start)]
    while pq:
        cost, u = heapq.heappop(pq)
        if cost > dist.get(u, float("inf")):
            continue
        for v, weight in graph.get(u, []):
            candidate = cost + weight
            if candidate < dist.get(v, float("inf")):
                dist[v] = candidate
                heapq.heappush(pq, (candidate, v))
    return dist

sample_graph = {"A": [("B", 4), ("C", 2)], "C": [("B", 1), ("D", 5)], "B": [("D", 2)], "D": []}
print(dijkstra_shortest_paths(sample_graph, "A"))  # {'A': 0, 'C': 2, 'B': 3, 'D': 5}</pre>
<div class="exercise-box"><span class="box-label">Worked Trace &amp; Practice Challenge</span>
In <code>sample_graph</code> above, notice node <code>B</code> initially discovers cost <code>4</code> via <code>A→B</code>, then relaxes to <code>3</code> via <code>A→C→B</code> before finalizing <code>D</code> at <code>5</code>. <b>Challenge:</b> Modify the routine to store parent pointers so callers reconstruct full shortest node paths alongside total cost.</div>
<div class="exercise-box"><span class="box-label">Review Questions &amp; Trace Verification</span>
<ol style="margin-bottom:0;">
  <li>Why does Dijkstra's algorithm fail silently on graphs containing negative edge weights, whereas Bellman-Ford handles negative weights cleanly at <code>O(|V||E|)</code> cost?</li>
  <li>Given recurrence <code>T(n) = 4T(n/2) + Θ(n)</code>, apply Case 1 of the Master Theorem to determine tight complexity <code>Θ(n<sup>2</sup>)</code>.</li>
  <li>Explain why Python's <code>dict</code> lookup runs in <code>O(1)</code> expected time while worst-case hash collisions could degrade theoretically without randomized string hashing (<code>PYTHONHASHSEED</code>).</li>
  <li>Trace 0/1 Knapsack capacity progression step-by-step on items <code>(w=2, v=3), (w=3, v=4), (w=4, v=6)</code> for bag capacity <code>W=5</code>, verifying why optimal value equals <code>7</code>.</li>
  <li>Compare BFS space complexity <code>O(|V|)</code> against recursive DFS stack space on wide shallow graphs versus deep linear chains.</li>
</ol>
</div>
""",
        },
    ],
    "references": [
        {
            "source": "MIT OpenCourseWare 6.006 — Introduction to Algorithms",
            "note": "Free lecture notes, recitations, and Python complexity problems under Creative Commons BY-NC-SA.",
            "url": "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/",
        },
        {
            "source": "Python 3 Standard Library — heapq, collections.deque & bisect",
            "note": "Official Python complexity documentation for heaps, FIFO queues, and binary search.",
            "url": "https://docs.python.org/3/library/heapq.html",
        },
        {
            "source": "OpenDSA Data Structures and Algorithms Project",
            "note": "Interactive open-source textbook covering sorting, recursion trees, DP, and shortest paths.",
            "url": "https://opendsa-server.cs.vt.edu/",
        },
        {
            "source": "Stanford CS161 — Design and Analysis of Algorithms Lecture Archive",
            "note": "Open university notes covering Master Theorem recurrences, greedy invariants, dynamic programming, and Dijkstra proofs.",
            "url": "https://web.stanford.edu/class/cs161/",
        },
    ],
}


GUIDE_7 = {
    "ebook_id": "EBECCB274E887B",
    "title": "Civic Rhetoric and Debate: An Original Learning Handbook",
    "subtitle": "Structured argumentation, evidence verification, logical fallacies, constructive disagreement, debate formats, rebuttal craft, and public speaking rubrics.",
    "category": "Academic",
    "genre": "Literature, Humanities",
    "cover_motif": "Civic Discourse  ·  Argumentation, Evidence & Debate Craft",
    "description": (
        "An original Smart Library humanities learning handbook covering argumentation, logical fallacies, "
        "debate formats, source auditing, rebuttals, ethical persuasion, and rubric evaluation (Pending Admin Review)."
    ),
    "learning_objectives": [
        "Construct valid arguments linking explicit claims, verified evidence, and logical warrants.",
        "Diagnose common formal and informal fallacies cleanly without dismissing underlying questions unfairly.",
        "Practice steel-man interpretation and constructive disagreement in civic forums.",
        "Organize speeches across parliamentary, policy, and public-forum timing structures.",
        "Apply objective assessment rubrics to evaluate delivery, evidence rigor, and rebuttal responsiveness.",
    ],
    "chapters": [
        {
            "heading": "Foundations of Argumentation",
            "body_html": """
<p>Civic rhetoric is the disciplined practice of examining public questions through reasons offered openly for fellow citizens to evaluate, question, and test. Unlike mere assertion or partisan shouting—which declares conclusions without inviting scrutiny—an <b>argument</b> links an explicit debatable <b>Claim</b> to supporting <b>Evidence</b> via an articulated logical bridge called a <b>Warrant</b>.</p>
<div class="diagram-wrap">
<svg width="450" height="115" viewBox="0 0 450 115" xmlns="http://www.w3.org/2000/svg">
  <rect x="12" y="18" width="120" height="44" rx="4" fill="#F7F4EE" stroke="#1E4D3B" stroke-width="1.3"/>
  <text x="72" y="38" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#1E4D3B">EVIDENCE (Data)</text>
  <text x="72" y="52" text-anchor="middle" font-size="8" fill="#555C53">Verifiable facts/metrics</text>
  <line x1="132" y1="40" x2="178" y2="40" stroke="#B28236" stroke-width="1.7"/>
  <polygon points="176,36 183,40 176,44" fill="#B28236"/>
  <rect x="183" y="18" width="122" height="44" rx="4" fill="#1E4D3B"/>
  <text x="244" y="38" text-anchor="middle" font-size="9.5" font-weight="bold" fill="#FFFFFF">CLAIM (Conclusion)</text>
  <text x="244" y="52" text-anchor="middle" font-size="8" fill="#F7F4EE">Qualified assertion</text>
  <rect x="85" y="74" width="215" height="30" rx="4" fill="#FAF6EC" stroke="#B28236" stroke-width="1.2"/>
  <text x="192" y="92" text-anchor="middle" font-size="8.6" font-weight="bold" fill="#7D5A1E">WARRANT: Logical bridge + Qualifier + Rebuttal bounds</text>
  <line x1="158" y1="40" x2="158" y2="74" stroke="#B28236" stroke-width="1.2" stroke-dasharray="3,2"/>
  <rect x="322" y="18" width="116" height="86" rx="4" fill="#F3F6F4" stroke="#24221F" stroke-width="1.2"/>
  <text x="380" y="42" text-anchor="middle" font-size="9" font-weight="bold" fill="#24221F">REBUTTAL TEST</text>
  <text x="380" y="60" text-anchor="middle" font-size="8" fill="#555C53">Unless counter-condition</text>
  <text x="380" y="74" text-anchor="middle" font-size="8" fill="#555C53">falsifies scope or data</text>
</svg>
<div class="diagram-caption">Figure 7.1: Toulmin-inspired civic argument architecture connecting verified data, reasoning warrants, qualifiers, and falsifiability boundaries.</div>
</div>
<p>Adding explicit <b>qualifiers</b> ("in urban corridors over 500,000 residents", "under current grid constraints") strengthens scholarly credibility by acknowledging real boundary conditions before an opponent exploits overstatement.</p>
""",
        },
        {
            "heading": "Evidence and Reasoning",
            "body_html": """
<p>Sound civic claims rely proportionally on empirical observations, statistical trends, primary historical texts, and peer-reviewed policy evaluations rather than isolated anecdotes. Inductive reasoning generalizes cautiously from representative samples while guarding against survivorship bias; deductive reasoning tests whether conclusions follow strictly from agreed premises.</p>
""",
        },
        {
            "heading": "Logical Fallacies",
            "body_html": """
<p>Recognizing recurring errors in reasoning equips speakers to refute flawed inferences concisely without turning debates into hostile name-calling:</p>
<table class="data-table">
  <thead>
    <tr><th>Fallacy</th><th>Structural Error</th><th>Constructive Refutation Prompt</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Straw Man</b></td><td>Distorting an opponent's nuanced claim into an extreme caricature before attacking it.</td><td>Clarify the opposing side's actual thesis and respond directly to its strongest version.</td></tr>
    <tr><td><b>False Dilemma</b></td><td>Presenting two extreme choices when viable middle alternatives exist.</td><td>Enumerate unstated hybrid policies or phased compromises cleanly.</td></tr>
    <tr><td><b>Ad Hominem</b></td><td>Attacking speaker character or motive instead of reasoning validity.</td><td>Separate source conflict audits from logical evaluation of cited data.</td></tr>
    <tr><td><b>Post Hoc</b></td><td>Equating temporal sequence ("B followed A") with proven causation.</td><td>Test confounding variables, control groups, and causal mechanisms.</td></tr>
  </tbody>
</table>
""",
        },
        {
            "heading": "Constructive Disagreement",
            "body_html": """
<p>Democratic deliberation requires treating disagreement not as personal combat, but as collaborative error correction. Practise the <b>Principle of Charity (Steel-Manning)</b>: restate an opponent's case accurately in words they would endorse before raising objections. Doing so signals intellectual honesty, disarms audience defensiveness, and concentrates discussion cleanly on genuine value or empirical disagreements.</p>
""",
        },
        {
            "heading": "Debate Structures",
            "body_html": """
<p>Formal debate formats impose strict symmetry over speaking order, time budgets, and burdens of proof. Across academic forums, three primary structures dominate: <b>Parliamentary Debate</b> (rapid-response policy motions emphasizing agile synthesis), <b>Policy / Cross-Examination Debate</b> (evidence-dense constructive cases with formal questioning periods), and <b>Public Forum</b> (accessible citizen-oriented rounds balancing clear framing with empirical clash).</p>
<table class="data-table">
  <thead>
    <tr><th>Speech Phase</th><th>Typical Timing</th><th>Core Strategic Responsibility</th></tr>
  </thead>
  <tbody>
    <tr><td>First Constructive (Prop / Opp)</td><td>5–7 minutes</td><td>Establish framework definitions, value criteria, and primary empirical contentions.</td></tr>
    <tr><td>Cross-Examination / Questions</td><td>2–3 minutes</td><td>Clarify factual baselines, expose hidden assumptions, and pin down scope concessions.</td></tr>
    <tr><td>Rebuttal Speeches</td><td>4–5 minutes</td><td>Answer opponent warrants systematically, rebuild endangered claims, introduce counter-metrics.</td></tr>
    <tr><td>Summary &amp; Final Focus</td><td>2–3 minutes</td><td>Synthesize deciding clash points and weigh timeframe, probability, and magnitude cleanly.</td></tr>
  </tbody>
</table>
<p>Respecting fixed time limits maintains procedural equality so neither side wins by filibustering opponents off the stage.</p>
""",
        },
        {
            "heading": "Research and Source Evaluation",
            "body_html": """
<p>Credible debaters evaluate references laterally before citing statistics on stage: verify primary origin, publication methodology, sample size, date currency, funding independence, and whether independent studies replicate the reported magnitude. Never strip qualifying error bars or confidence intervals out of scientific charts simply to sharpen rhetorical punchlines.</p>
<div class="note-box"><span class="box-label">Lateral Verification Checklist (C.R.A.A.P. Audit)</span>
Inspect <b>Currency</b> (is the policy figure pre- or post-intervention?), <b>Relevance</b> (does the metric actually match the motion's population?), <b>Authority</b> (primary government/academic statistics vs. secondary commentary), <b>Accuracy</b> (sample size and confidence intervals intact?), and <b>Purpose</b> (independent audit vs. sponsored advocacy).</div>
<p>Document full bibliographic links cleanly on preparation briefs so cross-examination partners can verify page numbers, dataset baselines, and denominators instantaneously.</p>
""",
        },
        {
            "heading": "Counterarguments and Rebuttals",
            "body_html": """
<p>Effective rebuttals extend beyond asserting "we disagree." Structure every point using concise four-step signposting: (1) <b>Identify</b> ("On the opponent's budget point..."), (2) <b>Evaluate</b> ("their projection omits five-year maintenance savings"), (3) <b>Prove</b> (cite audited figure or counter-mechanism), and (4) <b>Weigh Impact</b> ("making our phased investment net-positive over time").</p>
<p>Skilled debaters also distinguish <b>defensive responses</b> (mitigating the probability or scope of an opponent's claim) from <b>offensive turns</b> (accepting the opponent's factual mechanism while proving it triggers the opposite moral or fiscal conclusion). Turning an adversary's strongest premise into support for your own thesis frequently decides close policy rounds faster than minor statistical quibbles.</p>
<div class="example-box"><span class="box-label">Worked Example: Converting a Defensive Claim into an Impact Turn</span>
Suppose Opposition warns that extended evening library hours increase staffing overhead by 8%. Instead of merely doubting the percentage, Proposition acknowledges staffing cost while showing that evening workspace capacity cuts off-campus commuter delays for evening laboratory students and lowers first-year course attrition—making the staffing outlay yield positive institutional value.</div>
""",
        },
        {
            "heading": "Public Speaking",
            "body_html": """
<p>Vocal clarity, deliberate pacing (130–150 words per minute), purposeful pauses around key transitions, and steady eye scan across listeners ensure substantive arguments remain comprehensible without notes-reading monotony. Visual posture and calm breathing anchor authority far more convincingly than raised volume.</p>
<div class="example-box"><span class="box-label">Worked Delivery Audit: Eliminating Signpost Rush</span>
Many novice speakers compress contention transitions into rapid unbroken sentences while judges scramble to record citations. Pausing a clean full half-second before stating each contention title and summarizing comparative weight cleanly ("First on fiscal sustainability... Second on equitable branch reach...") raises listener retention sharply without changing word count.</div>
""",
        },
        {
            "heading": "Ethical Persuasion",
            "body_html": """
<p>Following classical Aristotelian ethics, durable civic trust integrates <b>Logos</b> (sound logic and accurate evidence), <b>Ethos</b> (fairness, transparency, willingness to concede narrow errors), and grounded <b>Pathos</b> (human stakes conveyed honestly without manipulative fear-mongering). Fabricating citations or distorting data forfeits long-term civic credibility permanently.</p>
<p>Equally important in shared library and civic forums is respecting intellectual symmetry: hold your own side's evidence to the exact same methodological threshold you demand of opponents. Conceding an uncertain minor premise candidly strengthens your primary argument far more than defending weak data tenaciously.</p>
""",
        },
        {
            "heading": "Debate Preparation Templates",
            "body_html": """
<pre class="code-block">RESOLUTION: [Clear Debatable Action Statement]
TEAM STANCE: Proposition / Opposition  |  CORE VALUE CRITERION: [e.g., Equitable Public Access]
CONTENTION 1: [Signpost Title]
  - Claim: ...
  - Primary Source &amp; Metric: [Citation, Year, Sample Scope]
  - Warrant &amp; Impact Comparison: ...
PREEMPTED COUNTER-ARGUMENT &amp; RESPONSE: ...</pre>
""",
        },
        {
            "heading": "Practical Debate Exercises",
            "body_html": """
<div class="exercise-box"><span class="box-label">Exercise 7.1 — Mutual Steel-Man Round</span>
Pair two learners on a library policy motion (e.g., extending weekend study-hall hours funded via modest print fees). Before offering any critique, Speaker B spends ninety seconds summarizing Speaker A's strongest argument until Speaker A confirms complete accuracy. Repeat in reverse.</div>
<div class="exercise-box"><span class="box-label">Exercise 7.2 — Three-Minute Impact Weighing Drill</span>
Draft one 90-second rebuttal addressing two competing impacts (short-term cost vs. long-term literacy equity) using explicit timeframe, magnitude, and reversibility weighing criteria.</div>
<div class="exercise-box"><span class="box-label">Exercise 7.3 — Fallacy Audit &amp; Constructive Rewrite</span>
Take a headline asserting "Towns building bike lanes see higher café revenues, proving bike lanes alone cure downtown recessions." Identify the causal flaw (confounding neighborhood revitalization variables / <i>post hoc</i> generalization), then rewrite the claim with defensible qualifiers and empirical data requirements.</div>
""",
        },
        {
            "heading": "Assessment Rubric",
            "body_html": """
<table class="data-table">
  <thead>
    <tr><th>Criterion (25 pts each)</th><th>Developing (10–15)</th><th>Proficient (16–21)</th><th>Exemplary (22–25)</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Claim &amp; Structure</b></td><td>Scattered points, unclear link to resolution</td><td>Organized contentions with clear signposting</td><td>Cohesive strategic framework &amp; prioritization</td></tr>
    <tr><td><b>Evidence &amp; Verification</b></td><td>Unverified assertions or stale anecdotes</td><td>Relevant primary sources with context</td><td>Cross-verified data with scope qualifiers</td></tr>
    <tr><td><b>Rebuttal Engagement</b></td><td>Ignores opponent arguments or caricatures</td><td>Answers main points systematically</td><td>Steel-mans, dismantles warrants &amp; weighs impact</td></tr>
    <tr><td><b>Delivery &amp; Ethics</b></td><td>Rushed monotone, dismissive tone</td><td>Clear cadence, respectful composure</td><td>Commanding clarity, fairness &amp; poise</td></tr>
  </tbody>
</table>
<div class="note-box"><span class="box-label">Moderator Summary Note &amp; Self-Review Prompts</span>
Pair quantitative rubric scores with two concrete written observations after every round: one preserved structural strength and one highest-leverage improvement for the speaker's next rehearsal cycle. After delivering any practice speech, record audio playback once and check three technical checkpoints: (1) Were transition signposts clearly separated by brief vocal pauses? (2) Did every statistical metric state population scope and year? (3) Were opposing arguments represented fairly before weighing comparative impacts?</div>
""",
        },
    ],
    "references": [
        {
            "source": "Stanford Encyclopedia of Philosophy — Informal Logic & Argumentation",
            "note": "Peer-reviewed open academic reference on warrants, fallacies, and dialectical norms.",
            "url": "https://plato.stanford.edu/entries/logic-informal/",
        },
        {
            "source": "Purdue OWL — Toulmin Argumentation & Rhetorical Appeals",
            "note": "Publicly accessible university writing lab documentation on argument structure.",
            "url": "https://owl.purdue.edu/",
        },
        {
            "source": "Open Textbook Library — Public Speaking & Civic Rhetoric OER",
            "note": "Open-licensed humanities textbooks covering delivery, research verification, and ethics.",
            "url": "https://open.umn.edu/opentextbooks/",
        },
        {
            "source": "Dartmouth Institute for Writing and Rhetoric — Argument & Civic Engagement",
            "note": "Open university faculty guides on evidence integration, counterarguments, and public discourse.",
            "url": "https://writing-speech.dartmouth.edu/learning/materials",
        },
    ],
}


GUIDE_8 = {
    "ebook_id": "EBA0660953854F",
    "title": "Typography and Editorial Design: An Original Study Workbook",
    "subtitle": "Letterform anatomy, typeface classifications, readability measure and leading, hierarchy, grid systems, web accessibility, and editorial layout exercises.",
    "category": "Academic",
    "genre": "Typography, Editorial Design",
    "cover_motif": "Editorial Craft  ·  Typography, Proportions & Accessible Grids",
    "description": (
        "An original Smart Library editorial workbook covering typeface anatomy, classifications, "
        "measure and leading readability rules, typographic hierarchy, grids, digital typography, and accessibility."
    ),
    "learning_objectives": [
        "Distinguish serif, sans-serif, slab, and monospace type classifications across editorial roles.",
        "Identify anatomical metrics including baseline, x-height, ascenders, descenders, and counters.",
        "Apply optimal reading measure (55–68 characters) and proportional leading across print and screens.",
        "Establish disciplined typographic scale hierarchies and multi-column modular layout grids.",
        "Verify digital readability against WCAG contrast ratios, fluid sizing, and keyboard-focus standards.",
    ],
    "chapters": [
        {
            "heading": "Typography Fundamentals",
            "body_html": """
<p>Typography gives durable visual voice to human thought. Far beyond decorative font selection, strong editorial typography reduces cognitive friction so readers glide smoothly across paragraphs, tables, captions, and headings without noticing mechanical seams. Every design decision—line length, vertical leading, whitespace proportion, scale contrast, and weight restraint—serves comprehension first.</p>
<p>Good editorial pages balance <b>macro-typography</b> (overall page proportions, margin rhythm, grid columns, chapter openings) with <b>micro-typography</b> (word spacing, kerning pairs, figure alignment, en-dashes vs. hyphens, and punctuation discipline).</p>
""",
        },
        {
            "heading": "Typeface Classifications",
            "body_html": """
<p>Historical evolution produced coherent typeface families suited to distinct editorial tasks:</p>
<table class="data-table">
  <thead>
    <tr><th>Classification</th><th>Visual Signatures</th><th>Primary Editorial Role</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Humanist / Old-Style Serif</b></td><td>Warm bracketed serifs, oblique stress axis, modulated strokes</td><td>Long-form narrative books, essays, literary headings</td></tr>
    <tr><td><b>Transitional &amp; Modern Serif</b></td><td>Sharper contrast between thick stems and fine hairlines</td><td>Editorial display titles, magazine mastheads, pull quotes</td></tr>
    <tr><td><b>Humanist Sans-Serif</b></td><td>Open apertures, subtle stroke modulation, generous x-height</td><td>UI labels, navigation bars, dense tabular metadata, captions</td></tr>
    <tr><td><b>Monospace</b></td><td>Uniform advance width per glyph</td><td>Source code listings, aligned tabular numbers, CLI commands</td></tr>
  </tbody>
</table>
""",
        },
        {
            "heading": "Font Anatomy",
            "body_html": """
<p>Comparing typefaces reliably at identical point sizes requires examining internal proportions rather than nominal point numbers alone. Two 11pt faces can look starkly different in apparent size because their <b>x-height</b> (height of lowercase letters such as <code>x</code>) differs dramatically.</p>
<div class="diagram-wrap">
<svg width="450" height="125" viewBox="0 0 450 125" xmlns="http://www.w3.org/2000/svg">
  <rect x="12" y="10" width="426" height="105" fill="#FAF8F3" stroke="#D6CFC0" stroke-width="1"/>
  <line x1="30" y1="28" x2="415" y2="28" stroke="#B28236" stroke-width="1" stroke-dasharray="3,2"/>
  <line x1="30" y1="48" x2="415" y2="48" stroke="#1E4D3B" stroke-width="1" stroke-dasharray="3,2"/>
  <line x1="30" y1="84" x2="415" y2="84" stroke="#24221F" stroke-width="1.3"/>
  <line x1="30" y1="104" x2="415" y2="104" stroke="#7D2E38" stroke-width="1" stroke-dasharray="3,2"/>
  <text x="65" y="84" font-size="48" font-family="serif" fill="#1E4D3B">Sphinx</text>
  <text x="315" y="25" font-size="8.3" fill="#7D5A1E">Ascender / Cap Line</text>
  <text x="315" y="45" font-size="8.3" font-weight="bold" fill="#1E4D3B">Mean Line (x-height)</text>
  <text x="315" y="81" font-size="8.3" font-weight="bold" fill="#24221F">Baseline</text>
  <text x="315" y="102" font-size="8.3" fill="#7D2E38">Descender Line</text>
</svg>
<div class="diagram-caption">Figure 8.1: Vertical reference lines governing typographic alignment, apparent scale, and clear descender/ascender clearance.</div>
</div>
<p>Open internal <b>counters</b> (spaces inside <code>e</code>, <code>a</code>, <code>o</code>) and tall apertures safeguard legibility under small metadata sizes or dark-mode rendering where anti-aliased stems appear slightly heavier.</p>
""",
        },
        {
            "heading": "Readability, Legibility, Measure & Leading",
            "body_html": """
<p><b>Legibility</b> evaluates how instantaneously individual glyphs separate from neighbours (for example, distinguishing uppercase <code>I</code>, lowercase <code>l</code>, and numeral <code>1</code>). <b>Readability</b> describes sustained comfort across whole pages. Two numerical parameters govern comfortable long-form reading above all others: <b>Measure</b> (horizontal line width) and <b>Leading</b> (baseline-to-baseline vertical spacing).</p>
<div class="note-box"><span class="box-label">Measure &amp; Leading Golden Range</span>
Optimal single-column prose spans an ideal measure of <b>55 to 68 characters per line</b> (roughly 9–12 words), paired with generous vertical leading of <b>1.35× to 1.55×</b> the body font size. Lines wider than 80 characters cause readers to lose their line-return anchor; lines narrower than 40 characters force choppy eye saccades and ragged hyphenation.</div>
""",
        },
        {
            "heading": "Typographic Hierarchy",
            "body_html": """
<p>Hierarchy organizes text into scannable intellectual layers without yelling via oversized neon borders or arbitrary typefaces. A disciplined editorial hierarchy varies at most two complementary variables per transition—typically size step (such as a clean <code>1.25</code> Major Third modular scale: 10pt → 12.5pt → 15.6pt → 19.5pt) combined with font weight, subtle color contrast, or whitespace margin above headings so readers distinguish chapter anchors, subheads, body prose, and metadata captions instantaneously.</p>
<p>Pairing serif editorial headlines with crisp sans-serif metadata controls strengthens scannability further: readers distinguish intellectual narrative immediately from interactive labels, filter tags, page counters, and numeric inventory counts without relying on heavy card outlines.</p>
<div class="note-box"><span class="box-label">Modular Scale &amp; Spacing Pairing Rule</span>
Keep vertical spacing tied proportionally to type size: use tighter gaps between a title and its subtitle (<code>4–6 pt</code>), moderate spacing between paragraphs (<code>7–9 pt</code>), and generous clearance above new major chapter headings (<code>16–20 pt</code>) so visual grouping reflects logical topical structure effortlessly.</div>
""",
        },
        {
            "heading": "Spacing and Alignment",
            "body_html": """
<p>Whitespace is structural architecture, not wasted void. Consistent baseline rhythm separates stacked elements proportionally: tighter vertical proximity pairs headings with their own opening paragraph (principle of grouping), while wider top margins clear the previous topic cleanly. Left-aligned (flush-left, ragged-right) body prose preserves uniform word spacing naturally on screens and narrow columns; full justification demands careful dictionary hyphenation so awkward white "rivers" never tear across sentences.</p>
""",
        },
        {
            "heading": "Grid Systems",
            "body_html": """
<p>An editorial <b>grid system</b>—whether a calm symmetrical book spread or a responsive 12-column digital grid—anchors book covers, metadata sidebars, callouts, and data tables onto shared vertical tracks. Consistent outer margins act like an archival museum mat framing prose away from viewport clutter, letting asymmetrical spreads feel intentional rather than accidental.</p>
<div class="diagram-wrap">
<svg width="450" height="98" viewBox="0 0 450 98" xmlns="http://www.w3.org/2000/svg">
  <rect x="12" y="10" width="426" height="78" rx="4" fill="#FFFFFF" stroke="#D6CFC0"/>
  <rect x="24" y="20" width="112" height="58" rx="3" fill="#F7F4EE" stroke="#1E4D3B" stroke-width="1.2"/>
  <text x="80" y="47" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#1E4D3B">Cover Mat (3:4)</text>
  <text x="80" y="61" text-anchor="middle" font-size="7.8" fill="#555C53">4 grid columns</text>
  <rect x="150" y="20" width="274" height="24" rx="3" fill="#FAF6EC" stroke="#B28236"/>
  <text x="287" y="36" text-anchor="middle" font-size="8.5" font-weight="bold" fill="#7D5A1E">Serif Title + Author + Metadata Row (8 columns)</text>
  <rect x="150" y="50" width="274" height="28" rx="3" fill="#F3F6F4" stroke="#C9D6CE"/>
  <text x="287" y="67" text-anchor="middle" font-size="8.2" fill="#252923">Measure-capped summary prose (max-width: 65ch)</text>
</svg>
<div class="diagram-caption">Figure 8.2: Two-zone 12-column editorial detail layout pairing a 3:4 portrait cover mat with measure-bounded prose.</div>
</div>
""",
        },
        {
            "heading": "Editorial Layout Principles",
            "body_html": """
<p>Cohesive publication systems maintain discipline across spreads: dedicate Page 1 solely to calm title hierarchy and authorship, align tables cleanly on shared decimal/numeric columns (<code>tabular-nums</code>), keep footnotes and references compact in crisp sans-serif, and avoid stacking competing box borders directly atop each other without neutral breathing room.</p>
<div class="example-box"><span class="box-label">Case Study: Unifying Digital Library Reader vs. Catalog Surfaces</span>
Reader and catalog workspaces carry distinct visual ergonomics. Catalog discovery pages favour bright archival paper (<code>#F7F4EE</code>) paired with deep forest ink (<code>#1E4D3B</code>) for calm scanning and metadata comparison. Conversely, long-session digital PDF readers benefit from a low-glare warm charcoal workspace (<code>#1A1917</code>) framing bright crisp document pages so UI chrome recedes quietly behind prose.</div>
""",
        },
        {
            "heading": "Digital Typography",
            "body_html": """
<pre class="code-block">/* Modular fluid editorial CSS tokens balancing comfort &amp; contrast */
:root {
  --ink-body: #1C2320;
  --bg-ivory: #F7F4EE;
  --measure-prose: 65ch;
}
.editorial-prose {
  font-family: "Newsreader", Georgia, serif;
  font-size: clamp(1rem, 0.96rem + 0.25vw, 1.125rem);
  line-height: 1.52;
  max-width: var(--measure-prose);
  color: var(--ink-body);
}</pre>
<p>Unlike fixed paper pages, web and digital readers span 390px smartphones to 1440px monitors. Modern CSS establishes fluid responsiveness via root <code>rem</code> tokens, <code>clamp()</code> display headings, explicit <code>font-display: swap</code> fallback stacks (pairing editorial serif with reliable system Georgia fallbacks), and crisp dark-mode contrast tuning (off-white warm ivory <code>#F2EFE9</code> over deep warm charcoal <code>#1A1917</code> prevents harsh halation fatigue).</p>
""",
        },
        {
            "heading": "Accessibility",
            "body_html": """
<p>Inclusive typography guarantees readability across visual and assistive differences. Enforce <b>WCAG AA</b> luminance contrast (at least <code>4.5:1</code> for body copy and <code>3:1</code> for large headings/UI borders), respect browser user zoom up to 200% without horizontal overflow, avoid conveying status strictly through color alone (pair badges with text labels/icons), and provide high-visibility keyboard focus rings.</p>
<p>Testing keyboard navigation explicitly ensures interactive links, citation buttons, and page controls display clear <code>outline</code> focus rings rather than relying solely on subtle hover lightness shifts unavailable to keyboard or switch-device readers.</p>
""",
        },
        {
            "heading": "Practical Design Exercises",
            "body_html": """
<div class="exercise-box"><span class="box-label">Exercise 8.1 — Refactoring an Over-Wide Measure Card</span>
Take an article container spanning 1,100px at 15px font size (~145 characters per line). Apply <code>max-width: 65ch</code>, set <code>line-height: 1.55</code>, pair a warm archival serif heading with a legible sans-serif metadata row, and verify responsive wrapping cleanly down to 390px.</div>
<div class="exercise-box"><span class="box-label">Exercise 8.2 — Contrast &amp; Scale Audit</span>
Compute luminance contrast between muted captions and background ivory surfaces, adjusting hex lightness until every interactive label satisfies ≥ 4.5:1 without sacrificing aesthetic warmth.</div>
<div class="exercise-box"><span class="box-label">Exercise 8.3 — Tabular Alignment &amp; Book Cover Aspect Preservation</span>
Audit an E-Book catalog grid where uploaded covers have uneven dimensions. Apply uniform <code>aspect-ratio: 3 / 4</code> mats paired with <code>object-fit: contain</code> rather than <code>cover</code> so author text along book edges is never cropped off, and align table counts using <code>font-variant-numeric: tabular-nums</code>.</div>
""",
        },
        {
            "heading": "Revision Checklist",
            "body_html": """
<table class="data-table">
  <thead>
    <tr><th>Audit Dimension</th><th>Target Standard</th><th>Verified?</th></tr>
  </thead>
  <tbody>
    <tr><td><b>Prose Measure</b></td><td>55–68 characters per line (~62ch CSS max-width)</td><td>[ ] Verified</td></tr>
    <tr><td><b>Vertical Leading</b></td><td>1.35–1.55 body line height; tighter 1.15–1.25 headings</td><td>[ ] Verified</td></tr>
    <tr><td><b>Type Restraint</b></td><td>Max 2 complementary font families + monospace where needed</td><td>[ ] Verified</td></tr>
    <tr><td><b>WCAG Luminance Contrast</b></td><td>≥ 4.5:1 body text &amp; form labels in light and dark modes</td><td>[ ] Verified</td></tr>
    <tr><td><b>Keyboard Focus Visibility</b></td><td>Explicit ≥ 2px visible focus ring on all interactive controls</td><td>[ ] Verified</td></tr>
  </tbody>
</table>
<div class="note-box"><span class="box-label">Editorial Restraint &amp; Final Pre-Press Verification</span>
Before introducing a new shadow, color accent, or rule border to fix visual clutter, test whether removing an unessential element and increasing margin whitespace resolves hierarchy more cleanly. When reviewing finished print or PDF layouts across portrait desktop, tablet, and 390px mobile viewports, inspect page turn rhythm, consistent baseline spacing beneath headings, tabular alignment of numeric badges, and full text selectability without cropped glyph edges.</div>
""",
        },
    ],
    "references": [
        {
            "source": "W3C Web Content Accessibility Guidelines (WCAG 2.2) — Visual Presentation & Contrast",
            "note": "Authoritative open international specification for contrast, line spacing, and text resize.",
            "url": "https://www.w3.org/TR/WCAG22/",
        },
        {
            "source": "Google Fonts Knowledge — Type Classifications, Anatomy & Pairing",
            "note": "Open educational reference covering serif/sans anatomy, apertures, and editorial readability.",
            "url": "https://fonts.google.com/knowledge",
        },
        {
            "source": "MDN Web Docs — CSS Typography, Units & Responsive Layout",
            "note": "Open documentation for CSS measure (ch units), line-height, clamp(), and grid alignment.",
            "url": "https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Text_styling",
        },
        {
            "source": "W3C Internationalization — Authoring HTML, Typography & Text Layout",
            "note": "Open technical reference covering line length, hyphenation, serif-sans pairing, and baseline consistency.",
            "url": "https://www.w3.org/International/techniques/authoring-html",
        },
    ],
}

GUIDES_PART_2 = [GUIDE_5, GUIDE_6, GUIDE_7, GUIDE_8]
