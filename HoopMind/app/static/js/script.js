document.getElementById("question-form").addEventListener("submit", async function (e) {
    e.preventDefault();

    const questionInput = document.getElementById("question-input");
    const loading = document.getElementById("loading");
    const output = document.getElementById("response-output");

    const question = questionInput.value.trim();
    if (!question) return;

    loading.style.display = "block";
    output.textContent = "";

    try {
        const response = await fetch("/ask", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ question })
        });

        const data = await response.json();
        const answer = data.response || "No answer received.";

        output.textContent = answer;

        // Optional: Speak the response
        if ("speechSynthesis" in window) {
            const msg = new SpeechSynthesisUtterance(answer);
            msg.lang = "en-US";
            msg.rate = 1;
            msg.pitch = 1;
            window.speechSynthesis.cancel();  // Stop prior speech
            window.speechSynthesis.speak(msg);
        }
    } catch (err) {
        output.textContent = "An error occurred. Please try again.";
        console.error(err);
    } finally {
        loading.style.display = "none";
        questionInput.value = "";
    }
});
