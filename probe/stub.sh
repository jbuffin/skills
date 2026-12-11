python3 -c 1; echo "stub_bash_exit=$?"
PATH=$(echo "$PATH" | tr ":" "\n" | grep -v -i -e python312 -e windowsapps | paste -sd:) python -c 1; echo "missing_bash_exit=$?"
