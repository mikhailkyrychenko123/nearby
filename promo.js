const cover = document.querySelector(".cover");
const navigation = cover.querySelector(".slide-nav");
const figures = Array.from(cover.querySelectorAll("figure"));
const copy = [
  ["What sounds good today?", "Pick a plan. Meet your people. See where it goes."],
  ["Say hi. Reveal photos.", "Send a gift. Unlock three photos. Find your dream twin."],
];
let slide = 0;

function showSlide(change) {
  slide = (slide + change + copy.length) % copy.length;
  figures.forEach((figure, index) => { figure.hidden = index !== slide; });
  cover.classList.toggle("creatures", slide === 1);
  document.querySelector("#hero-title").textContent = copy[slide][0];
  document.querySelector("#hero-line").textContent = copy[slide][1];
  document.querySelector("#hero-count").textContent = `${slide + 1} / ${copy.length}`;
}

for (const button of navigation.querySelectorAll("button")) {
  button.addEventListener("click", () => showSlide(Number(button.dataset.direction)));
}
navigation.addEventListener("keydown", event => {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  showSlide(event.key === "ArrowLeft" ? -1 : 1);
});
navigation.hidden = false;
