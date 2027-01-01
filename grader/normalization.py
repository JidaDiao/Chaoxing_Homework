def normalize_score(
    student_scores,
    normalized_min=60,
    normalized_max=85,
    original_min=20,
    original_max=90,
    pulling_students_up=True,
):
    """Map the configured band linearly without reducing a lifted score."""

    def scale(score):
        if original_max <= original_min or score < original_min:
            return score
        if score > original_max:
            return max(score, normalized_max) if pulling_students_up else score
        fraction = (score - original_min) / (original_max - original_min)
        mapped = normalized_min + fraction * (normalized_max - normalized_min)
        return max(score, mapped) if pulling_students_up else mapped

    return {name: scale(score) for name, score in student_scores.items()}
