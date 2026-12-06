from django import forms

MULTIPLE_CHOICES = (
    ("排程數", "統計排程結果"),
    ("派工數F", "統計派工結果"),
    ("QC數", "統計QC數結果"),
    ("入倉數", "入倉數結果"),
)


class UpdateJsonForm(forms.Form):
    json_choice = forms.MultipleChoiceField(widget=forms.CheckboxSelectMultiple, required=True,
                                            choices=MULTIPLE_CHOICES, initial=["排程數","派工數F","QC數","入倉數" ])
